// Vista Auditor / Evidencias (F10–F11): expediente, completitud, hash, verificación,
// prueba negativa con copia alterada y descarga sólo tras VERIFIED (URL temporal).
import { api } from "../api.js";
import { badge, dateTime, h, mount, short, toast } from "../util.js";

export function auditorView(root, user, scope) {
  const out = h("div");
  const sid = h("input", { type: "text", value: scope[0] || "NX-001", "aria-label": "Estudiante" });
  const course = h("input", { type: "text", value: "CS301", "aria-label": "Curso" });
  const asmt = h("input", { type: "text", value: "ASMT-101", "aria-label": "Evaluación" });
  mount(root, h("section", { class: "panel" },
    h("header", {}, h("h2", {}, "Expediente de evidencias académicas"), h("span", { class: "small muted" }, `Ámbito: ${scope.join(", ") || "sin ámbito (demo de acceso denegado)"}`)),
    h("div", { class: "row" }, h("label", {}, "Estudiante"), sid, h("label", {}, "Curso"), course, h("label", {}, "Evaluación"), asmt,
      h("button", { class: "btn", onclick: load }, "Buscar"))), out);

  async function load() {
    mount(out, h("p", { class: "muted" }, "Consultando API Evidencias (Cloud Run IAM vía WIF)…"));
    try {
      const q = new URLSearchParams({ studentId: sid.value.trim(), courseId: course.value.trim(), assessmentId: asmt.value.trim() });
      render(await api("GET", `/v1/evidence?${q}`));
    } catch (e) { mount(out, h("div", { class: "callout err" }, `${e.status || ""} ${e.message}`)); }
  }

  async function verify(ev, mode) {
    try {
      const r = await api("POST", `/v1/evidence/${encodeURIComponent(ev.evidenceId)}/verify`, { body: { mode } });
      toast(`${r.result}: ${r.target}`);
      mount(detail, h("div", { class: "callout " + (r.result === "VERIFIED" ? "ok" : "err") },
        h("strong", {}, `${r.result} (${r.target})`), h("div", { class: "mono small" }, `esperado ${r.expectedSha256}`),
        h("div", { class: "mono small" }, `calculado ${r.computedSha256}`), h("div", { class: "small" }, r.note)));
      if (mode === "custody") load();
    } catch (e) { toast(`${e.status || ""} ${e.message}`); }
  }

  async function download(ev) {
    try {
      const r = await api("GET", `/v1/evidence/${encodeURIComponent(ev.evidenceId)}/download`);
      mount(detail, h("div", { class: "callout ok" }, `Enlace temporal (${r.mode}, ${r.expiresInSeconds}s): `,
        h("a", { href: r.url, target: "_blank", rel: "noopener noreferrer" }, "abrir evidencia")));
    } catch (e) { toast(`${e.status || ""} ${e.message}`); }
  }

  const detail = h("div");
  function render(data) {
    const c = data.completeness || {};
    mount(out, h("section", { class: "panel" },
      h("div", { class: "row" }, h("h3", {}, "Completitud"), badge(c.status),
        (c.missing || []).length ? h("span", { class: "small" }, "Faltan: " + c.missing.map((m) => `${m.source}/${m.kind}`).join(", ")) : null),
      h("table", {}, h("thead", {}, h("tr", {}, ["Pieza", "Origen", "SHA-256", "Gen.", "Custodia", "Verificación", ""].map((t) => h("th", {}, t)))),
        h("tbody", {}, (data.items || []).map((ev) => h("tr", {},
          h("td", {}, h("strong", {}, ev.kind), h("div", { class: "small muted mono" }, ev.evidenceId)),
          h("td", {}, ev.source, h("div", { class: "small muted" }, ev.hashOrigin === "source+ingest" ? "hash de origen validado" : "hash desde ingesta")),
          h("td", { class: "mono small", title: ev.sha256 }, short(ev.sha256, 16)), h("td", { class: "small" }, ev.generation),
          h("td", { class: "small" }, badge(ev.status), h("div", {}, dateTime(ev.custodiedAt))),
          h("td", {}, ev.lastVerification ? badge(ev.lastVerification.result) : badge("PENDING", "sin verificar")),
          h("td", {}, h("div", { class: "row" },
            h("button", { class: "btn secondary", onclick: () => verify(ev, "custody") }, "Verificar"),
            h("button", { class: "btn ghost", onclick: () => verify(ev, "tampered-copy"), title: "AC16: copia alterada; el original no se modifica" }, "Copia alterada"),
            h("button", { class: "btn ghost", disabled: ev.lastVerification?.result !== "VERIFIED", onclick: () => download(ev) }, "Descargar"))))))),
      detail, h("p", { class: "small muted" }, data.retentionNote || "")));
  }
  load();
  return () => {};
}
