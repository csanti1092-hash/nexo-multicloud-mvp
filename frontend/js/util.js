// Utilidades de UI sin dependencias. Todo el contenido dinámico se inserta con
// textContent (nunca innerHTML con datos) para evitar XSS.

export function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") el.className = v;
    else if (k.startsWith("on") && typeof v === "function") el.addEventListener(k.slice(2), v);
    else if (k === "dataset") Object.assign(el.dataset, v);
    else el.setAttribute(k, v === true ? "" : String(v));
  }
  for (const c of children.flat(Infinity)) {
    if (c === null || c === undefined || c === false) continue;
    el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return el;
}

export const soles = (cents) =>
  "S/ " + (Number(cents || 0) / 100).toLocaleString("es-PE", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

export const time = (iso) => (iso ? new Date(iso).toLocaleTimeString("es-PE", { hour12: false }) : "—");
export const dateTime = (iso) => (iso ? new Date(iso).toLocaleString("es-PE", { hour12: false }) : "—");
export const short = (s, n = 12) => (s && s.length > n ? s.slice(0, n) + "…" : s || "—");

export function uuid() {
  return crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) + Math.random().toString(16).slice(2);
}

const BADGE = {
  SUCCESS: ["b-ok", "✔"], ENROLLED: ["b-ok", "✔"], VERIFIED: ["b-ok", "✔"], CUSTODIED: ["b-ok", "✔"],
  COMPLETE: ["b-ok", "✔"], BAJO: ["b-ok", "●"],
  ERROR: ["b-err", "✖"], REJECTED: ["b-err", "✖"], MISMATCH: ["b-err", "✖"], ALTO: ["b-err", "▲"],
  RETRYING: ["b-warn", "↻"], COMPENSATING: ["b-warn", "↺"], COMPENSATED: ["b-warn", "↺"],
  REFUNDED: ["b-warn", "↺"], MANUAL_REVIEW: ["b-warn", "⚠"], INCOMPLETE: ["b-warn", "⚠"], MEDIO: ["b-warn", "■"],
  RUNNING: ["b-run", "▶"], PAID: ["b-run", "▶"], PENDING_REGISTRATION: ["b-run", "▶"],
  PAYMENT_PENDING: ["b-run", "▶"], RESERVED: ["b-run", "▶"], VALIDATED: ["b-run", "▶"], RECEIVED: ["b-run", "▶"],
  UNKNOWN: ["b-pending", "?"], PENDING: ["b-pending", "…"], OUT: ["b-out", "⊘"],
};

export function badge(state, label) {
  const [cls, icon] = BADGE[state] || ["b-pending", "•"];
  return h("span", { class: `badge ${cls}`, title: state }, icon, " ", label || state || "—");
}

let toastTimer;
export function toast(msg) {
  const t = document.getElementById("toast");
  t.textContent = msg;
  t.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.classList.remove("show"), 3800);
}

export function mount(target, ...nodes) {
  target.replaceChildren(...nodes.flat());
}

// Polling acotado: intervalo base, backoff si no hay cambios, se detiene al salir de la vista.
export function poller(fn, { base = 2000, max = 10000, stopWhen = () => false } = {}) {
  let delay = base, timer = null, last = "", stopped = false;
  async function tick() {
    if (stopped) return;
    try {
      const res = await fn();
      const sig = JSON.stringify(res);
      delay = sig === last ? Math.min(max, delay * 1.5) : base;
      last = sig;
      if (stopWhen(res)) return;
    } catch (e) { delay = Math.min(max, delay * 2); }
    timer = setTimeout(tick, delay);
  }
  tick();
  return { stop() { stopped = true; clearTimeout(timer); } };
}

export function overlaps(a, b) {
  return a.day === b.day && a.start < b.end && b.start < a.end;
}

export function conflictsAmong(sections) {
  const bad = new Set();
  for (let i = 0; i < sections.length; i++)
    for (let j = i + 1; j < sections.length; j++)
      if (sections[i].schedule.some((x) => sections[j].schedule.some((y) => overlaps(x, y)))) {
        bad.add(sections[i].sectionId); bad.add(sections[j].sectionId);
      }
  return bad;
}

const DAYS = ["LUN", "MAR", "MIE", "JUE", "VIE", "SAB"];
// Horario semanal 07:00–21:00 en filas de 30 min (CSSOM, compatible con CSP sin estilos inline).
export function scheduleGrid(entries) {
  const grid = h("div", { class: "schedule", role: "table", "aria-label": "Horario semanal" });
  grid.append(h("div", { class: "day" }, ""));
  DAYS.forEach((d) => grid.append(h("div", { class: "day" }, d)));
  for (let hr = 7; hr < 21; hr++) {
    const lab = h("div", { class: "hour" }, `${String(hr).padStart(2, "0")}:00`);
    lab.style.gridColumn = "1"; lab.style.gridRow = `${(hr - 7) * 2 + 2} / span 2`;
    grid.append(lab);
  }
  const row = (t) => { const [hh, mm] = t.split(":").map(Number); return (hh - 7) * 2 + (mm >= 30 ? 1 : 0) + 2; };
  for (const e of entries) {
    for (const s of e.schedule || []) {
      const col = DAYS.indexOf(s.day);
      if (col < 0) continue;
      const el = h("div", { class: `slot ${e.kind || ""}`, title: `${e.name} ${s.start}-${s.end}` },
        h("strong", {}, e.sectionId), " ", e.name);
      el.style.gridColumn = String(col + 2);
      el.style.gridRow = `${row(s.start)} / ${row(s.end)}`;
      grid.append(el);
    }
  }
  return grid;
}
