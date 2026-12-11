// Adaptador de autenticación (SPEC §9). Un único modo por despliegue:
//  - "mock": IdP de prueba con JWT RS256 (NO es Microsoft Entra ID; se indica en la UI)
//  - "entra": MSAL Authorization Code + PKCE (requiere App Registration; ver docs/05-seguridad.md)
// El token se guarda sólo en memoria/sessionStorage de la pestaña; nunca secretos en la SPA.

const KEY = "nexo.session";
let session = null;
const listeners = new Set();

function load() {
  try { session = JSON.parse(sessionStorage.getItem(KEY) || "null"); } catch { session = null; }
  if (session && session.expiresAt < Date.now()) session = null;
}

export const auth = {
  mode: (window.NEXO_CONFIG || {}).authMode || "mock",
  user() { if (!session) load(); return session && session.user; },
  token() { if (!session) load(); return session && session.expiresAt > Date.now() ? session.token : null; },
  onChange(fn) { listeners.add(fn); },
  async login(username, password) {
    if (this.mode !== "mock") throw new Error("Modo Entra: configure MSAL (docs/05-seguridad.md)");
    const res = await fetch(((window.NEXO_CONFIG || {}).apiBase || "") + "/v1/auth/login", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ username, password }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.message || "No se pudo iniciar sesión");
    session = { token: data.access_token, user: data.user, expiresAt: Date.now() + (data.expires_in - 15) * 1000 };
    try { sessionStorage.setItem(KEY, JSON.stringify(session)); } catch { /* modo privado */ }
    listeners.forEach((f) => f(session.user));
    return session.user;
  },
  logout(reason) {
    session = null;
    try { sessionStorage.removeItem(KEY); } catch { /* noop */ }
    listeners.forEach((f) => f(null, reason));
  },
};
