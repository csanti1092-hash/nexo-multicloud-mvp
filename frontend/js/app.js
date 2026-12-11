// Shell de la SPA: login (adaptador de autenticación), pestañas por rol y vistas.
import { config } from "./api.js";
import { auth } from "./auth.js";
import { h, mount, toast } from "./util.js";
import { auditorView } from "./views/auditor.js";
import { helpdeskView } from "./views/helpdesk.js";
import { opsView } from "./views/ops.js";
import { studentView } from "./views/student.js";
import { tutorView } from "./views/tutor.js";

const VIEWS = {
  Student: [["Matrícula", studentView]],
  Tutor: [["Estudiante 360", tutorView]],
  Auditor: [["Evidencias", auditorView]],
  Administrator: [["Cloud Operations", opsView]],
  HelpDesk: [["Mesa de Ayuda", helpdeskView]],
};

const view = document.getElementById("view");
const tabs = document.getElementById("tabs");
let cleanup = null;

document.getElementById("buildInfo").textContent =
  `v${config.version || "?"} · ${config.environment || ""} · pagos: ${config.paymentsProvider || "azure"}`;
const banner = document.getElementById("authBanner");
if (auth.mode === "mock") {
  banner.hidden = false;
  banner.textContent = "Autenticación de DEMO (IdP mock con JWT RS256). No es Microsoft Entra ID; no usar en producción.";
}

function renderSession(user) {
  const s = document.getElementById("session");
  mount(s, user ? [h("span", {}, user.displayName), h("span", { class: "role" }, user.role),
    h("button", { class: "btn ghost", onclick: () => auth.logout() }, "Salir")] : []);
}

async function loginScreen(reason) {
  mount(tabs);
  let accounts = [];
  try {
    const r = await fetch((config.apiBase || "") + "/v1/auth/accounts");
    accounts = (await r.json()).accounts || [];
  } catch { /* sin lista: ingreso manual */ }
  const user = h("input", { type: "text", autocomplete: "username", "aria-label": "Usuario", value: accounts[0]?.username || "" });
  const pass = h("input", { type: "password", autocomplete: "current-password", "aria-label": "Contraseña de demo" });
  const err = h("div");
  const pick = (u, btn) => { user.value = u; [...btn.parentElement.children].forEach((b) => b.setAttribute("aria-pressed", b === btn)); };
  const submit = async (e) => {
    e.preventDefault();
    try { await auth.login(user.value.trim(), pass.value); }
    catch (ex) { mount(err, h("div", { class: "callout err" }, ex.message)); }
  };
  mount(view, h("section", { class: "panel login" },
    h("h2", {}, "Ingresar"),
    reason ? h("div", { class: "callout warn" }, reason) : null,
    h("p", { class: "small muted" }, "Cuentas ficticias por rol. La contraseña de demo la entrega el equipo (se genera en el despliegue y no está en el repositorio)."),
    h("div", { class: "accounts" }, accounts.map((a) => h("button", { class: "acc", type: "button", "aria-pressed": "false",
      onclick: (ev) => pick(a.username, ev.currentTarget) }, h("strong", {}, a.role), h("div", { class: "small" }, a.displayName)))),
    h("form", { class: "stack", onsubmit: submit },
      h("label", {}, "Usuario"), user, h("label", {}, "Contraseña"), pass,
      h("button", { class: "btn", type: "submit" }, "Ingresar")), err));
}

function home(user) {
  const list = VIEWS[user.role] || [];
  mount(tabs, list.map(([name, fn], i) => h("button", { "aria-selected": i === 0 ? "true" : "false",
    onclick: (e) => { [...tabs.children].forEach((b) => b.setAttribute("aria-selected", b === e.currentTarget)); open(fn, user); } }, name)));
  if (list[0]) open(list[0][1], user);
  else mount(view, h("p", {}, "Rol sin vistas."));
}

function open(fn, user) {
  if (cleanup) cleanup();
  cleanup = fn(view, user, user.scope || []) || null;
  view.focus();
}

auth.onChange((user, reason) => {
  if (cleanup) { cleanup(); cleanup = null; }
  renderSession(user);
  if (user) home(user); else loginScreen(reason);
});

const u = auth.user();
renderSession(u);
if (u) home(u); else loginScreen();
window.addEventListener("unhandledrejection", (e) => toast(e.reason?.message || "Error"));
