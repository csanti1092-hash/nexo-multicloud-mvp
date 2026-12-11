"""Utilidades HTTP: respuestas API Gateway, errores uniformes y cliente saliente.

SPEC §6: error uniforme ``{code,message,correlationId,retryable}``; nunca stack
traces; ``X-Correlation-Id`` y ``traceparent`` en entrada y salida.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import urllib.error
import urllib.request
from typing import Any

from . import obs

ALLOWED_ORIGIN = os.environ.get("ALLOWED_ORIGIN", "*")
_CID_RE = re.compile(r"^[A-Za-z0-9._:-]{4,80}$")

STATUS_BY_CODE = {
    "BAD_REQUEST": 400, "UNAUTHENTICATED": 401, "FORBIDDEN": 403, "NOT_FOUND": 404,
    "CONFLICT": 409, "BUSINESS_RULE": 422, "RATE_LIMITED": 429, "UNAVAILABLE": 503,
    "INTERNAL": 500,
}


class ApiError(Exception):
    def __init__(self, code: str, message: str, retryable: bool = False, status: int | None = None,
                 details: dict | None = None):
        super().__init__(message)
        self.code, self.message, self.retryable = code, message, retryable
        self.status = status or STATUS_BY_CODE.get(code, 500)
        self.details = details or {}


class TransientError(Exception):
    """Error transitorio: Step Functions / SQS deben reintentar."""


class BusinessError(Exception):
    """Error de negocio permanente: no se reintenta (SPEC §4 I-01 regla 6)."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def headers(event: dict) -> dict:
    return {k.lower(): v for k, v in (event.get("headers") or {}).items()}


def correlation_id(event: dict) -> str:
    cid = headers(event).get("x-correlation-id")
    if cid and _CID_RE.match(cid):
        return cid
    return "COR-" + secrets.token_hex(6).upper()


def body_json(event: dict) -> dict:
    raw = event.get("body") or "{}"
    if event.get("isBase64Encoded"):
        import base64
        raw = base64.b64decode(raw).decode()
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ApiError("BAD_REQUEST", "JSON inválido") from exc
    if not isinstance(data, dict):
        raise ApiError("BAD_REQUEST", "Se esperaba un objeto JSON")
    return data


def respond(status: int, body: Any, extra_headers: dict | None = None) -> dict:
    ctx = obs.context()
    hdrs = {
        "Content-Type": "application/json",
        "Access-Control-Allow-Origin": ALLOWED_ORIGIN,
        "Access-Control-Allow-Headers": "Authorization,Content-Type,Idempotency-Key,X-Correlation-Id,traceparent",
        "Access-Control-Allow-Methods": "GET,POST,PUT,OPTIONS",
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
    }
    if ctx.get("correlationId"):
        hdrs["X-Correlation-Id"] = ctx["correlationId"]
    hdrs["traceparent"] = obs.traceparent()
    hdrs.update(extra_headers or {})
    return {"statusCode": status, "headers": hdrs, "body": json.dumps(body, default=str)}


def error_response(err: ApiError) -> dict:
    payload = {"code": err.code, "message": err.message,
               "correlationId": obs.context().get("correlationId"), "retryable": err.retryable}
    payload.update(err.details)
    return respond(err.status, payload)


def api_handler(fn):
    """Decorador para handlers de API Gateway (proxy). Maneja contexto y errores."""

    def wrapper(event, context):
        cid = correlation_id(event)
        obs.reset(cid, headers(event).get("traceparent"))
        obs.bind(operation=f"{event.get('httpMethod')} {event.get('resource')}")
        try:
            return fn(event, context)
        except ApiError as err:
            obs.warn("api_error", errorCode=err.code, status=err.status)
            return error_response(err)
        except BusinessError as err:
            return error_response(ApiError("BUSINESS_RULE", str(err), details={"reason": err.code}))
        except TransientError as err:
            obs.warn("transient_error", error=str(err))
            return error_response(ApiError("UNAVAILABLE", "Servicio temporalmente no disponible", True))
        except Exception as err:  # noqa: BLE001
            obs.error("unhandled_error", errorType=type(err).__name__)
            return error_response(ApiError("INTERNAL", "Error interno"))

    return wrapper


def principal(event: dict) -> dict:
    """Contexto del Lambda Authorizer (sub, role, studentId, scope)."""
    ctx = (event.get("requestContext") or {}).get("authorizer") or {}
    if not ctx.get("sub"):
        raise ApiError("UNAUTHENTICATED", "Token requerido")
    return {"sub": ctx.get("sub"), "role": ctx.get("role"), "studentId": ctx.get("studentId") or None,
            "scope": [s for s in (ctx.get("scope") or "").split(",") if s],
            "name": ctx.get("name")}


def require_role(p: dict, *roles: str) -> None:
    if p.get("role") not in roles:
        raise ApiError("FORBIDDEN", "Rol no autorizado para esta operación")


# --------------------------------------------------------------- cliente saliente
def call(method: str, url: str, body: Any | None = None, headers_: dict | None = None,
         timeout: float = 4.0) -> tuple[int, Any]:
    """HTTP saliente con traceparent/correlationId. Devuelve (status, json|texto)."""
    data = None if body is None else json.dumps(body).encode()
    hdrs = {"Content-Type": "application/json", "traceparent": obs.traceparent()}
    cid = obs.context().get("correlationId")
    if cid:
        hdrs["X-Correlation-Id"] = cid
    hdrs.update(headers_ or {})
    req = urllib.request.Request(url, data=data, method=method, headers=hdrs)  # noqa: S310 - URLs de config
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - URLs de config
            raw = resp.read().decode() or "{}"
            status = resp.status
    except urllib.error.HTTPError as exc:
        raw, status = exc.read().decode() or "{}", exc.code
    except (urllib.error.URLError, TimeoutError) as exc:
        raise TransientError(f"network:{type(exc).__name__}") from exc
    try:
        return status, json.loads(raw)
    except json.JSONDecodeError:
        return status, raw
