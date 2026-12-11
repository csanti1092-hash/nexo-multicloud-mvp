// Cloud Operations Dashboard (SPEC §8): escenarios a la izquierda, resultado y topología
// al centro (carriles AWS/Azure/GCP/mocks), timeline a la derecha; pestañas Métricas,
// Trazas y FinOps. Sólo se resaltan nodos realmente observados; sin animación ficticia.
import { api } from "../api.js";
import { LANES, NAME } from "../topology.js";
import { badge, dateTime, h, mount, poller, soles, time, toast } from "../util.js";

const SCENARIOS = [
  ["happy", "Flujo feliz", "AC02"], ["transient", "Timeout Core x2 tras pago", "AC04"],
  ["lost_response", "Core registra y pierde respuesta", "AC05"], ["uncertain", "Resultado incierto persistente", "AC05"],
  ["definitive", "Rechazo definitivo → compensación", "AC06"], ["duplicate_webhook", "Webhook duplicado", "AC03"],
  ["relay_failure", "Fallo del relay tras commit", "AC18"], ["core_down", "Core caído (consulta CQRS)", "AC01"],
];

export function opsView(root) {
  let current = null, opPoll = null;
  const left = h("div", { class: "stack" }), center = h("div", { class: "stack" }), right = h("div", { class: "timeline" });
  const tabsBox = h("div");
  mount(root, h("div", { class: "grid g3" },
    h("section", { class: "panel" }, h("h2", {}, "Escenarios"), left),
    h("section", { class: "panel" }, center),
    h("section", { class: "panel" }, h("h2", {}, "Timeline correlacionado"), right)),
    h("section", { class: "panel" }, tabsBox));

  async function setScenario(sc) {
    try { await api("POST", "/v1/demo/scenarios", { body: { scenario: sc } }); toast(`Escenario activo: ${sc}`); loadState(); }
    catch (e) { toast(e.message); }
  }
  async function runJob(job) {
    try { const r = await api("POST", `/v1/demo/jobs/${job}`); toast(`Job ${job}: ${r.status || "iniciado"}`); }
    catch (e) { toast(`${job}: ${e.message}`); }
  }

  const stateBox = h("div", { class: "small" });
  async function loadState() {
    try {
      const s = await api("GET", "/v1/demo/state");
      mount(stateBox, h("div", {}, h("div", {}, "runId ", h("span", { class: "mono" }, s.runId), " · escenario ", h("strong", {}, s.scenario)),
        h("div", { class: "muted" }, "Cupos Core: " + (s.sections || []).map((x) => `${x.sectionId}=${x.seats}`).join(" ")),
        h("div", { class: "muted" }, "Llamadas Core: " + (s.counters?.["core-calls"] ?? 0) + " · upserts LMS: " + (s.counters?.["lms-upserts"] ?? 0))));
    } catch (e) { mount(stateBox, h("span", { class: "muted" }, e.message)); }
  }

  mount(left,
    h("p", { class: "small muted" }, "Configuración administrativa aislada por runId (el fallo no se elige desde la ruta de matrícula)."),
    SCENARIOS.map(([id, label, ac]) => h("button", { class: "btn ghost", onclick: () => setScenario(id) }, `${label} · ${ac}`)),
    h("hr"),
    h("button", { class: "btn secondary", onclick: async () => { await api("POST", "/v1/demo/reset"); toast("Fixtures restaurados (runId nuevo)"); loadState(); } }, "Restaurar datos de prueba"),
    h("button", { class: "btn secondary", onclick: () => runJob("ingest") }, "Ejecutar Ingesta (I-02)"),
    h("button", { class: "btn secondary", onclick: () => runJob("evidence") }, "Ejecutar Recolección (I-03)"),
    h("button", { class: "btn secondary", onclick: () => runJob("risk") }, "Reevaluar riesgo pendiente"),
    h("button", { class: "btn ghost", onclick: async () => { const r = await api("POST", "/v1/demo/outbox/replay"); toast(`Outbox: ${r.republished}/${r.pending} re-publicados`); } }, "Runbook: reenviar outbox"),
    h("h3", {}, "Estado de mocks"), stateBox);

  const recentBox = h("div", { class: "row" });
  const resultBox = h("div");
  const lanesBox = h("div", { class: "lanes" });
  mount(center, h("header", {}, h("h2", {}, "Ejecución"), h("button", { class: "btn ghost", onclick: loadRecent }, "Actualizar")),
    recentBox, resultBox, lanesBox,
    h("p", { class: "small muted" }, "✔ éxito · ✖ error · ↻ reintento · ↺ compensación · ? sin datos · ⊘ fuera del MVP. El error histórico permanece visible tras la recuperación."));

  async function loadRecent() {
    const r = await api("GET", "/v1/operations");
    mount(recentBox, (r.items || []).map((o) => h("button", { class: "btn ghost small", onclick: () => select(o.correlationId) },
      `${o.requestId || o.correlationId} · ${o.studentId || ""}`)));
    if (!current && r.items?.length) select(r.items[0].correlationId);
  }

  function renderLanes(nodes) {
    const byId = Object.fromEntries((nodes || []).map((n) => [n.componentId, n]));
    mount(lanesBox, LANES.map((lane) => h("div", { class: `lane ${lane.id}` }, h("h4", {}, lane.title),
      lane.nodes.map(([id, name, out]) => {
        const n = byId[id];
        const st = out ? "OUT" : n ? n.state : "PENDING";
        return h("div", { class: `node s-${st} ${out ? "out" : ""}`, title: id },
          h("span", { class: "nm" }, name),
          h("span", { class: "st" }, n?.hadError && n.state === "SUCCESS" ? badge("RETRYING", `${n.errors} err`) : null,
            badge(st, out ? "fuera MVP" : n ? (n.attempts ? `${n.state} #${n.attempts}` : n.state) : "—")));
      }))));
  }

  function renderOp(op) {
    const b = op.business || {};
    mount(resultBox, h("div", { class: "kpis" },
      h("div", { class: "kpi" }, h("div", { class: "small muted" }, "Estado de negocio"), h("div", { class: "v" }, badge(op.status))),
      h("div", { class: "kpi" }, h("div", { class: "small muted" }, "Cobros efectivos"), h("div", { class: "v" }, String(b.paymentCount ?? "—"))),
      h("div", { class: "kpi" }, h("div", { class: "small muted" }, "Importe"), h("div", { class: "v" }, b.amount ? soles(b.amount) : "—")),
      h("div", { class: "kpi" }, h("div", { class: "small muted" }, "Persistido / Telemetría"),
        h("div", { class: "small" }, `${time(op.updatedAt)} / ${time(op.telemetryAsOf)}`),
        h("div", { class: "small muted" }, `GCP: ${op.gcpTelemetry}`))));
    renderLanes(op.nodes);
    mount(right, (op.timeline || []).map((t) => h("div", { class: `ev ${t.state}` },
      h("div", {}, h("strong", {}, time(t.observedAt)), " ", NAME[t.componentId] || t.componentId, t.origin === "mock" ? " (mock)" : ""),
      h("div", {}, `${t.operation} · ${t.state}${t.attempt ? " · intento " + t.attempt : ""}${t.durationMs != null ? " · " + t.durationMs + " ms" : ""}${t.errorCode ? " · " + t.errorCode : ""}`),
      h("div", { class: "muted mono" }, `${t.source || ""} ${t.traceId ? "trace " + t.traceId.slice(0, 12) : ""} ${t.eventId ? "· " + t.eventId : ""}`))));
    traces = op.traces;
  }

  function select(cid) {
    current = cid;
    opPoll?.stop();
    let stable = 0;
    opPoll = poller(async () => { const op = await api("GET", `/v1/operations/${encodeURIComponent(cid)}`); renderOp(op); return op; },
      { base: 2000, max: 10000, stopWhen: (op) => {
        const terminal = ["ENROLLED", "REFUNDED", "REJECTED", "MANUAL_REVIEW"].includes(op.status);
        stable = terminal ? stable + 1 : 0;
        return stable > 5;
      } });
  }

  // Pestañas inferiores
  let traces = null;
  const tabBtns = h("div", { class: "row" });
  const tabBody = h("div");
  const TABS = {
    "Métricas": async () => {
      const s = await api("GET", "/v1/operations/summary");
      return h("div", { class: "grid g2" },
        h("div", {}, h("h3", {}, "Latencia por componente (n = muestra)"), h("table", {}, h("thead", {}, h("tr", {}, ["Componente", "n", "p50", "p95"].map((t) => h("th", {}, t)))),
          h("tbody", {}, s.latency.map((l) => h("tr", {}, h("td", {}, NAME[l.componentId] || l.componentId), h("td", {}, l.n), h("td", {}, l.p50 ?? "—"), h("td", {}, l.p95 ?? (l.note || "—"))))))),
        h("div", {}, h("h3", {}, "Colas y DLQ"), h("table", {}, h("thead", {}, h("tr", {}, ["Cola", "Visibles", "En vuelo"].map((t) => h("th", {}, t)))),
          h("tbody", {}, s.queues.map((q) => h("tr", { class: q.isDlq && q.visible > 0 ? "conflict" : "" }, h("td", { class: "mono small" }, q.queue), h("td", {}, q.visible ?? q.state), h("td", {}, q.inFlight ?? "—"))))),
          h("p", { class: "small muted" }, `Ventana: ${s.window} · generado ${dateTime(s.generatedAt)}`)));
    },
    "Trazas": async () => h("div", { class: "stack" },
      !traces ? h("p", { class: "muted" }, "Seleccione una operación.") : null,
      traces?.stepFunctions ? h("div", {}, "Step Functions: ", h("a", { href: traces.stepFunctions.url, target: "_blank", rel: "noopener" }, "historial de ejecución")) : null,
      h("div", {}, h("strong", {}, "AWS X-Ray: "), (traces?.xray || []).map((t) => h("a", { href: t.url, target: "_blank", rel: "noopener", class: "mono small" }, t.traceId + " "))),
      h("div", {}, h("strong", {}, "Cloud Trace: "), (traces?.cloudTrace || []).map((t) => h("a", { href: t.url, target: "_blank", rel: "noopener", class: "mono small" }, t.traceId.slice(0, 16) + "… "))),
      h("p", { class: "small muted" }, "Las trazas nativas pueden tardar más que los hitos de negocio; se muestran por separado.")),
    "FinOps": async () => {
      const f = await api("GET", "/v1/finops");
      return h("div", { class: "stack" },
        h("div", { class: "kpis" }, Object.entries(f.clouds).map(([c, v]) => h("div", { class: "kpi" },
          h("div", { class: "small muted" }, c.toUpperCase() + " (estimado/mes)"), h("div", { class: "v" }, `US$ ${v.subtotal.toFixed(2)}`),
          h("div", { class: "small muted" }, `presupuesto US$ ${v.budgetUsd}`)))),
        h("div", {}, `Total estimado US$ ${f.total} · con 30% contingencia US$ ${f.totalWithContingency30}`),
        h("table", {}, h("thead", {}, h("tr", {}, ["Presupuesto", "Límite", "Real", "Pronóstico", "Fuente"].map((t) => h("th", {}, t)))),
          h("tbody", {}, (f.budgets || []).map((b) => h("tr", {}, h("td", {}, b.name || b.cloud), h("td", {}, b.limitUsd ?? "—"), h("td", {}, b.actualUsd ?? b.state ?? "—"), h("td", {}, b.forecastUsd ?? "—"), h("td", { class: "small" }, b.source || b.error || ""))))),
        h("pre", { class: "small mono" }, JSON.stringify(f.budgetStatus, null, 1)),
        h("div", { class: "small" }, "Etiquetas: ", Object.entries(f.tags).map(([k, v]) => `${k}=${v}`).join(" · ")),
        h("p", { class: "small muted" }, f.note));
    },
  };
  async function openTab(name) {
    [...tabBtns.children].forEach((b) => b.setAttribute("aria-selected", b.textContent === name));
    mount(tabBody, h("p", { class: "muted" }, "Cargando…"));
    try { mount(tabBody, await TABS[name]()); } catch (e) { mount(tabBody, h("div", { class: "callout err" }, e.message)); }
  }
  Object.keys(TABS).forEach((n) => tabBtns.append(h("button", { class: "btn ghost", onclick: () => openTab(n) }, n)));
  mount(tabsBox, tabBtns, tabBody);

  loadState(); loadRecent().catch((e) => toast(e.message)); openTab("Métricas");
  return () => opPoll?.stop();
}
