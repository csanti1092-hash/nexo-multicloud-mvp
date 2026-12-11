// Cliente HTTP: Bearer token, X-Correlation-Id por operación, Idempotency-Key explícita.
import { auth } from "./auth.js";

const CFG = window.NEXO_CONFIG || {};
export const config = CFG;

export class ApiError extends Error {
  constructor(status, body) {
    super((body && body.message) || `HTTP ${status}`);
    this.status = status; this.body = body || {};
  }
}

export async function api(method, path, { body, idempotencyKey, correlationId } = {}) {
  const headers = { "Content-Type": "application/json" };
  const token = auth.token();
  if (token) headers.Authorization = `Bearer ${token}`;
  if (idempotencyKey) headers["Idempotency-Key"] = idempotencyKey;
  if (correlationId) headers["X-Correlation-Id"] = correlationId;
  const res = await fetch((CFG.apiBase || "") + path, {
    method, headers, body: body ? JSON.stringify(body) : undefined, cache: "no-store",
  });
  let data = null;
  try { data = await res.json(); } catch { data = null; }
  if (res.status === 401 && token) { auth.logout("Sesión expirada (token de 10 min). Vuelva a ingresar."); }
  if (!res.ok) throw new ApiError(res.status, data);
  return data;
}

export function newCorrelationId() {
  return "COR-" + Math.random().toString(16).slice(2, 10).toUpperCase();
}
