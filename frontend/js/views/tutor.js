// Vista Tutor / Estudiante 360 (F07–F09): perfil consolidado con fuente y frescura,
// riesgo explicable, intervenciones. Sólo estudiantes del ámbito asignado.
import { api } from "../api.js";
import { badge, dateTime, h, mount, soles, toast, uuid } from "../util.js";

const LABELS = {
  lms_days_without_access: "Días sin LMS", lms_partial_grade: "Nota parcial LMS", overdue_debt_cents: "Deuda vencida",
  withdrawal_request: "Solicitud de retiro", open_claims: "Reclamos abiertos", crm_segment: "Segmento CRM",
  employability_status: "Empleabilidad", satisfaction_score: "Satisfacción (encuesta)", enrollment_status: "Matrícula",
  last_payment: "Último pago (AWS)", payment_status: "Pago (Azure)",
};

function fmtValue(type, v) {
  if (type === "overdue_debt_cents") return soles(v);
  if (v && typeof v === "object") return Object.entries(v).map(([k, x]) => `${k}: ${Array.isArray(x) ? x.join(",") : x}`).join(" · ");
  return String(v);
}

export function tutorView(root, user, scope) {
  const out = h("div");
  const input = h("input", { type: "text", value: scope[0] || "NX-001", "aria-label": "Código de estudiante" });
  mount(root, h("section", { class: "panel" },
    h("header", {}, h("h2", {}, "Estudiante 360"), h("span", { class: "small muted" }, `Ámbito asignado: ${scope.join(", ") || "ninguno"}`)),
    h("div", { class: "row" }, input, h("button", { class: "btn", onclick: () => load(input.value.trim()) }, "Buscar"),
      scope.map((s) => h("button", { class: "btn ghost", onclick: () => { input.value = s; load(s); } }, s)))), out);

  async function load(sid) {
    mount(out, h("p", { class: "muted" }, "Consultando API Estudiante 360 (GCP vía WIF)…"));
    try {
      const [p, iv] = await Promise.all([api("GET", `/v1/students/${encodeURIComponent(sid)}`),
        api("GET", `/v1/students/${encodeURIComponent(sid)}/interventions`)]);
      render(p, iv.items || []);
    } catch (e) { mount(out, h("div", { class: "callout err" }, `${e.status || ""} ${e.message}`)); }
  }

  function render(p, interventions) {
    const prof = p.profile || {};
    const factors = prof.factors || [];
    const typeSel = h("select", {}, ["LLAMADA", "REUNION", "DERIVACION_BIENESTAR", "CORREO"].map((t) => h("option", { value: t }, t)));
    const note = h("textarea", { maxlength: 500, placeholder: "Nota de la intervención (sin datos sensibles reales)" });
    let key = uuid();
    mount(out, h("div", { class: "grid g2" },
      h("section", { class: "panel" },
        h("header", {}, h("h2", {}, `${prof.name || p.studentId} · ${p.studentId}`), h("span", { class: "small muted" }, `perfil v${prof.profileVersion || 0} · ${dateTime(p.asOf)}`)),
        h("div", { class: "small muted" }, `${prof.program || ""} · Fuentes vinculadas: ${Object.keys(prof.sourceRefs || {}).join(", ")}`),
        h("table", {}, h("thead", {}, h("tr", {}, ["Señal", "Valor", "Fuente", "Observado", "Versión"].map((t) => h("th", {}, t)))),
          h("tbody", {}, (p.signals || []).sort((a, b) => a.signalType.localeCompare(b.signalType)).map((s) => h("tr", {},
            h("td", {}, LABELS[s.signalType] || s.signalType), h("td", {}, fmtValue(s.signalType, s.value)),
            h("td", {}, s.source), h("td", { class: "small" }, dateTime(s.observedAt)), h("td", {}, s.sourceVersion))))),
        h("p", { class: "small muted" }, p.historicalNote || "")),
      h("div", { class: "stack" },
        h("section", { class: "panel" },
          h("h2", {}, "Riesgo de deserción"),
          prof.riskLevel ? h("div", { class: "row" }, h("span", { class: `kpi v risk-${prof.riskLevel}` }, `${prof.riskLevel} · ${prof.riskScore}`),
            (prof.riskFlags || []).map((f) => badge("INCOMPLETE", f))) : badge("UNKNOWN", "sin evaluación"),
          h("ul", {}, factors.map((f) => h("li", {}, `${f.applied ? "✔" : "○"} ${f.description}: +${f.points} (valor ${fmtValue(f.factor === "OVERDUE_DEBT" ? "overdue_debt_cents" : "", f.value)}, fuente ${f.source})`))),
          (prof.missingSignals || []).length ? h("div", { class: "callout warn small" }, `Datos faltantes (no equivalen a cero): ${prof.missingSignals.join(", ")}`) : null,
          h("p", { class: "small muted" }, "Indicador de apoyo; el tutor decide la acción. Registrar una intervención no cambia el riesgo.")),
        h("section", { class: "panel" },
          h("h2", {}, "Intervenciones"),
          h("div", { class: "stack" }, h("label", {}, "Tipo"), typeSel, h("label", {}, "Nota"), note,
            h("button", { class: "btn", onclick: async (e) => {
              e.target.disabled = true;
              try {
                await api("POST", `/v1/students/${p.studentId}/interventions`, { body: { type: typeSel.value, note: note.value }, idempotencyKey: key });
                toast("Intervención registrada y auditada"); key = uuid(); load(p.studentId);
              } catch (err) { toast(`${err.status || ""} ${err.message}`); e.target.disabled = false; }
            } }, "Registrar intervención")),
          h("ul", { class: "small" }, interventions.map((i) => h("li", {}, `${dateTime(i.createdAt)} · ${i.type} · ${i.status} · ${i.tutorName || i.tutorId}: ${i.note}`)))))));
  }

  if (scope[0]) load(scope[0]);
  return () => {};
}
