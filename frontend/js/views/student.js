// Vista Estudiante: oferta CQRS con cupos en tiempo (casi) real, carrito multi-curso
// con un solo cobro, horario con cruces, SAGA con estados y pago idempotente.
import { api, ApiError, config, newCorrelationId } from "../api.js";
import { badge, conflictsAmong, h, mount, poller, scheduleGrid, soles, time, toast, uuid } from "../util.js";

const FLOW = ["RECEIVED", "VALIDATED", "RESERVED", "PAYMENT_PENDING", "PAID", "PENDING_REGISTRATION", "ENROLLED"];
const REASONS = {
  SCHEDULE_CONFLICT: "Cruce de horario", PREREQUISITE_MISSING: "Falta prerrequisito", BLOCKING_DEBT: "Deuda bloqueante",
  ALREADY_ENROLLED: "Ya matriculado", SECTION_NOT_FOUND: "Sección inexistente", NO_SEATS: "Sin cupos",
  RESERVATION_EXPIRED: "Reserva expirada (no se cobró)", REGISTRATION_REJECTED: "Core rechazó el registro",
  SECTION_CANCELLED: "Sección cancelada por el Core",
};

export function studentView(root, user) {
  const state = { offer: null, selected: new Set(), request: null, enrolled: [], pending: false, payKey: null,
                  createKey: null, cid: null, pollers: [] };
  const offerBox = h("div"), cartBox = h("div"), reqBox = h("div"), schedBox = h("div"), histBox = h("div");

  mount(root,
    h("div", { class: "grid g2" },
      h("section", { class: "panel" },
        h("header", {}, h("h2", {}, `Oferta ${config.term || "2027-I"}`),
          h("span", { class: "small muted", id: "asof" }, "")),
        h("p", { class: "small muted" }, "Vista CQRS eventualmente consistente: los cupos son referenciales y la reserva se valida contra el Core."),
        offerBox),
      h("div", { class: "stack" },
        h("section", { class: "panel" }, h("h2", {}, "Mi selección"), cartBox),
        h("section", { class: "panel" }, h("h2", {}, "Solicitud en curso"), reqBox))),
    h("div", { class: "grid g2" },
      h("section", { class: "panel" }, h("h2", {}, "Horario semanal (selección + matriculado)"), schedBox),
      h("section", { class: "panel" }, h("h2", {}, "Mis solicitudes"), histBox)));

  function selectedSections() {
    return (state.offer?.sections || []).filter((s) => state.selected.has(s.sectionId));
  }

  function renderOffer() {
    const secs = state.offer?.sections || [];
    document.getElementById("asof").textContent = state.offer ? `actualizado ${time(state.offer.asOf)}` : "";
    const bad = conflictsAmong([...selectedSections(), ...state.enrolled.map((e) => ({ ...e, sectionId: e.sectionId }))]);
    mount(offerBox, h("table", {},
      h("thead", {}, h("tr", {}, ["", "Sección", "Curso", "Horario", "Créditos", "Costo", "Cupos"].map((t) => h("th", {}, t)))),
      h("tbody", {}, secs.map((s) => {
        const enrolled = state.enrolled.some((e) => e.sectionId === s.sectionId);
        const cb = h("input", { type: "checkbox", "aria-label": `Seleccionar ${s.sectionId}`,
          checked: state.selected.has(s.sectionId), disabled: enrolled || state.pending,
          onchange: (e) => { e.target.checked ? state.selected.add(s.sectionId) : state.selected.delete(s.sectionId); renderAll(); } });
        return h("tr", { class: [state.selected.has(s.sectionId) ? "selected" : "", bad.has(s.sectionId) && state.selected.has(s.sectionId) ? "conflict" : ""].join(" ") },
          h("td", {}, cb), h("td", { class: "mono" }, s.sectionId),
          h("td", {}, s.name, h("div", { class: "small muted" }, `${s.courseId} · ${s.teacher || ""}${s.prereqs?.length ? " · req. " + s.prereqs.join(", ") : ""}`)),
          h("td", { class: "small" }, s.schedule.map((x) => `${x.day} ${x.start}-${x.end}`).join(" · ")),
          h("td", {}, s.credits), h("td", {}, soles(s.priceCents)),
          h("td", { class: s.availableSeats <= 1 ? "seats-low" : "" }, enrolled ? badge("ENROLLED", "matriculado") : `${s.availableSeats}/${s.capacity}`));
      }))));
  }

  function renderCart() {
    const secs = selectedSections();
    const total = secs.reduce((a, s) => a + s.priceCents, 0);
    const bad = conflictsAmong(secs);
    mount(cartBox,
      secs.length === 0 ? h("p", { class: "muted" }, "Seleccione una o más secciones.") :
        h("div", { class: "stack" },
          h("div", {}, secs.map((s) => h("div", { class: "row" }, h("span", { class: "mono" }, s.sectionId), s.name, h("span", { class: "muted" }, soles(s.priceCents))))),
          h("div", { class: "row" }, h("strong", {}, `Total (un solo cobro): ${soles(total)}`)),
          bad.size ? h("div", { class: "callout warn" }, `Posible cruce de horario: ${[...bad].join(", ")}. El backend lo validará.`) : null,
          h("button", { class: "btn", disabled: state.pending, onclick: start }, "Validar y reservar")));
  }

  function renderRequest() {
    const r = state.request;
    if (!r) { mount(reqBox, h("p", { class: "muted" }, "Sin solicitud activa.")); return; }
    const idx = FLOW.indexOf(r.status);
    const terminalBad = ["REJECTED", "REFUNDED", "MANUAL_REVIEW", "COMPENSATING"].includes(r.status);
    const steps = h("div", { class: "steps" }, FLOW.map((s, i) => h("span", {
      class: "step " + (r.status === s ? (terminalBad ? "bad" : "current") : i < idx ? "done" : "") }, s)));
    const parts = [
      h("div", { class: "row" }, h("span", { class: "mono" }, r.requestId), badge(r.status), h("span", { class: "muted small" }, `correlationId ${r.correlationId || ""}`)),
      steps,
      r.message ? h("div", { class: "callout " + (r.status === "ENROLLED" ? "ok" : terminalBad ? "warn" : "") }, r.message) : null,
      r.reason ? h("div", { class: "small" }, "Motivo: ", REASONS[r.reason] || r.reason) : null,
      h("div", { class: "small muted" }, `Importe: ${soles(r.amount)} · Secciones: ${(r.sections || []).map((s) => s.sectionId).join(", ")}`),
    ];
    if (r.status === "PAYMENT_PENDING") {
      const secsLeft = r.reservationExpiresAt ? Math.max(0, r.reservationExpiresAt - Math.floor(Date.now() / 1000)) : null;
      parts.push(h("div", { class: "row" },
        h("button", { class: "btn", id: "payBtn", disabled: state.paying, onclick: pay }, `Pagar ${soles(r.amount)}`),
        secsLeft !== null ? h("span", { class: "small muted" }, `reserva vigente ~${secsLeft}s`) : null));
    }
    if (["PAID", "PENDING_REGISTRATION", "ENROLLED"].includes(r.status) && state.payKey) {
      parts.push(h("button", { class: "btn ghost small", onclick: pay, title: "Demostración AC03: reenvía la misma Idempotency-Key" },
        "Repetir pago (demo: no genera nuevo cobro)"));
    }
    parts.push(h("details", {}, h("summary", { class: "small" }, "Hitos"),
      h("ul", { class: "small" }, (r.milestones || []).map((m) => h("li", {}, `${time(m.at)} · ${m.status}${m.note ? " · " + m.note : ""}`)))));
    mount(reqBox, h("div", { class: "stack" }, parts));
  }

  function renderSchedule() {
    const entries = [
      ...state.enrolled.map((e) => ({ ...e, kind: "enrolled" })),
      ...selectedSections().map((s) => ({ ...s, kind: conflictsAmong([...selectedSections(), ...state.enrolled]).has(s.sectionId) ? "conflict" : "" })),
    ];
    mount(schedBox, scheduleGrid(entries),
      h("p", { class: "small muted" }, "Verde: matriculado · Azul: seleccionado · Rojo: cruce detectado."));
  }

  function renderAll() { renderOffer(); renderCart(); renderSchedule(); renderRequest(); }

  async function loadOffer() {
    state.offer = await api("GET", `/v1/offer?term=${encodeURIComponent(config.term || "2027-I")}`);
    renderOffer();
    return state.offer.asOf;
  }

  async function loadMine() {
    const [sched, mine] = await Promise.all([api("GET", "/v1/me/schedule"), api("GET", "/v1/enrollments")]);
    state.enrolled = sched.enrolled || [];
    mount(histBox, (mine.items || []).length === 0 ? h("p", { class: "muted" }, "Sin solicitudes.") :
      h("table", {}, h("thead", {}, h("tr", {}, ["Solicitud", "Estado", "Importe", "Creada"].map((t) => h("th", {}, t)))),
        h("tbody", {}, mine.items.map((r) => h("tr", { onclick: () => track(r.requestId, r.correlationId) },
          h("td", { class: "mono" }, r.requestId), h("td", {}, badge(r.status)), h("td", {}, soles(r.amount)), h("td", {}, time(r.createdAt)))))));
    const active = (mine.items || []).find((r) => !["ENROLLED", "REJECTED", "REFUNDED", "MANUAL_REVIEW"].includes(r.status));
    if (active && !state.request) track(active.requestId, active.correlationId);
    renderAll();
  }

  async function start() {
    const sectionIds = [...state.selected];
    state.createKey = state.createKey || uuid(); // misma clave si el usuario reintenta
    state.cid = newCorrelationId();
    state.pending = true; renderAll();
    try {
      const res = await api("POST", "/v1/enrollments", { body: { term: config.term, sectionIds },
        idempotencyKey: state.createKey, correlationId: state.cid });
      toast(`Solicitud ${res.requestId} aceptada (202). Procesando SAGA…`);
      state.createKey = null; state.payKey = null; state.selected.clear();
      track(res.requestId, res.correlationId);
    } catch (e) {
      state.pending = false; state.createKey = null;
      const reasons = e instanceof ApiError ? (e.body.reasons || []) : [];
      mount(reqBox, h("div", { class: "callout err" }, h("strong", {}, e.message),
        h("ul", {}, reasons.map((r) => h("li", {}, `${REASONS[r.code] || r.code} ${r.sectionId || (r.sections || []).join(" ↔ ") || ""}${r.missing ? " (" + r.missing.join(", ") + ")" : ""}`)))));
      renderOffer(); renderCart();
    }
  }

  function track(requestId, cid) {
    state.pollers.filter((p) => p.kind === "req").forEach((p) => p.stop());
    state.pending = true;
    const p = poller(async () => {
      const r = await api("GET", `/v1/enrollments/${requestId}`, { correlationId: cid });
      state.request = r; renderRequest();
      return r.status;
    }, { base: config.pollMs || 2000, stopWhen: (s) => {
      const done = ["ENROLLED", "REJECTED", "REFUNDED", "MANUAL_REVIEW"].includes(s);
      if (done) { state.pending = false; loadMine(); loadOffer(); }
      return done;
    } });
    p.kind = "req"; state.pollers.push(p);
  }

  async function pay() {
    const r = state.request;
    state.payKey = state.payKey || uuid();
    state.paying = true; renderRequest();
    try {
      const res = await api("POST", `/v1/enrollments/${r.requestId}/pay`, { body: { paymentOrderId: r.orderId },
        idempotencyKey: state.payKey, correlationId: r.correlationId });
      toast(res.message || "Pago enviado");
    } catch (e) { toast(`Pago: ${e.message}`); }
    finally { state.paying = false; }
  }

  const offerPoll = poller(loadOffer, { base: 5000, max: 15000 });
  state.pollers.push(offerPoll);
  loadMine().catch((e) => toast(e.message));
  return () => state.pollers.forEach((p) => p.stop());
}
