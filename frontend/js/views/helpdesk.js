// Vista Mesa de Ayuda (heredada de V4): consulta de solicitudes por alumno y su
// timeline correlacionado, sin enlaces técnicos ni acciones de escritura.
import { api } from "../api.js";
import { badge, h, mount, soles, time } from "../util.js";

const GUIDE = {
  PAID: "El pago está confirmado. Indicar al alumno que NO vuelva a pagar; la matrícula se completa automáticamente.",
  PENDING_REGISTRATION: "Pago confirmado, registro en curso con reintentos automáticos. No reprocesar pago.",
  MANUAL_REVIEW: "Resultado incierto: escalar a Operaciones con el correlationId. No ofrecer reembolso manual sin confirmación.",
  REFUNDED: "La matrícula fue rechazada por el Core y el pago se revirtió (reversa confirmada).",
  REJECTED: "Solicitud rechazada antes del cobro (sin cargo).",
  ENROLLED: "Matrícula confirmada.",
};

export function helpdeskView(root) {
  const input = h("input", { type: "text", value: "NX-001", "aria-label": "Código de estudiante" });
  const list = h("div"), detail = h("div");
  mount(root, h("div", { class: "grid g2" },
    h("section", { class: "panel" }, h("h2", {}, "Mesa de Ayuda · Solicitudes por estudiante"),
      h("div", { class: "row" }, input, h("button", { class: "btn", onclick: load }, "Buscar")), list),
    h("section", { class: "panel" }, h("h2", {}, "Detalle y guía de atención"), detail)));

  async function load() {
    try {
      const res = await api("GET", `/v1/enrollments?studentId=${encodeURIComponent(input.value.trim())}`);
      mount(list, h("table", {}, h("thead", {}, h("tr", {}, ["Solicitud", "Estado", "Importe", "Creada"].map((t) => h("th", {}, t)))),
        h("tbody", {}, (res.items || []).map((r) => h("tr", { onclick: () => show(r) },
          h("td", { class: "mono" }, r.requestId), h("td", {}, badge(r.status)), h("td", {}, soles(r.amount)), h("td", {}, time(r.createdAt)))))));
    } catch (e) { mount(list, h("div", { class: "callout err" }, e.message)); }
  }

  async function show(r) {
    const op = await api("GET", `/v1/operations/${encodeURIComponent(r.correlationId)}`).catch(() => null);
    mount(detail, h("div", { class: "stack" },
      h("div", { class: "row" }, h("span", { class: "mono" }, r.requestId), badge(r.status)),
      h("div", { class: "callout" }, GUIDE[r.status] || r.message || ""),
      h("div", { class: "small muted" }, `correlationId ${r.correlationId}`),
      h("ul", { class: "small" }, (op?.timeline || []).map((t) => h("li", {}, `${time(t.observedAt)} · ${t.componentId} · ${t.operation} · ${t.state}${t.attempt ? " · intento " + t.attempt : ""}`)))));
  }
  load();
  return () => {};
}
