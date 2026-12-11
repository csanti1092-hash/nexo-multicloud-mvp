"""API Académica (Adapter, PAT11): encapsula Core Académico y Core Financiero.

Invocada con IAM (Lambda Invoke) por Gestión Reservas/Matrícula. Normaliza
errores del Core: 409 sin cupos y 422 no elegible -> ``BusinessError``
(no se reintenta); 5xx/timeout -> ``TransientError`` (reintento acotado).
"""
from __future__ import annotations

from ..common import config, obs, timeline
from ..common.aws_http import signed_call
from ..common.http import BusinessError, TransientError

BASE = config.env("MOCKS_BASE_URL", "")


def _core(method: str, path: str, body: dict | None = None, run_id: str | None = None):
    with obs.Timer() as t:
        status, data = signed_call(method, f"{BASE}/mock/{path}", body,
                                   extra_headers={"X-Run-Id": run_id} if run_id else None)
    comp = "mock.core-financial" if path.startswith("finance") else "mock.core-academic"
    state = "SUCCESS" if status < 400 else ("ERROR" if status >= 500 else "REJECTED")
    timeline.record(comp, f"{method} /{path.split('?')[0]}", state, origin="mock", duration_ms=t.ms,
                    error_code=None if status < 400 else (data or {}).get("code"))
    if status >= 500:
        raise TransientError(f"core_{status}")
    return status, data


def _dispatch(event, context):
    ctx = event.get("context") or {}
    obs.reset(ctx.get("correlationId"), ctx.get("traceparent"))
    obs.bind(component="aws.api-academica")
    action, p = event["action"], event.get("payload") or {}
    run = p.get("runId")
    if action == "eligibility":
        status, data = _core("POST", "core/eligibility", {"studentId": p["studentId"],
                                                          "sectionIds": p["sectionIds"], "term": p["term"]}, run)
        return data
    if action == "reserve":
        status, data = _core("POST", "core/reservations", {
            "reservationId": p["reservationId"], "studentId": p["studentId"],
            "sectionIds": p["sectionIds"], "ttlSeconds": p.get("ttlSeconds", 120)}, run)
        if status == 409:
            raise BusinessError("NO_SEATS", "Sin cupos disponibles")
        if status >= 400:
            raise BusinessError((data or {}).get("code", "RESERVATION_FAILED"), "Reserva rechazada")
        return data
    if action == "get_reservation":
        return _core("GET", f"core/reservations/{p['reservationId']}", None, run)[1]
    if action == "release":
        status, data = _core("POST", f"core/reservations/{p['reservationId']}/release", {}, run)
        if status == 404:
            return {"status": "NOT_FOUND"}
        return data
    if action == "protect":
        return _core("POST", f"core/reservations/{p['reservationId']}/protect", {}, run)[1]
    if action == "account":
        return _core("GET", f"finance/accounts/{p['studentId']}", None, run)[1]
    if action == "ledger":
        return _core("POST", "finance/ledger", p["entry"], run)[1]
    if action == "admin":
        if p.get("path") not in ("scenario", "reset", "state"):
            raise ValueError("ruta admin no permitida")
        status, data = signed_call(p["method"], f"{BASE}/mock/admin/{p['path']}", p.get("body"))
        if status >= 400:
            raise BusinessError("MOCKS_ADMIN_FAILED", f"mocks admin {status}")
        return data
    raise ValueError(f"Acción no soportada: {action}")



def handler(event, context):
    """Errores de negocio viajan como dato (no FunctionError) para no reintentarlos."""
    try:
        return _dispatch(event, context)
    except BusinessError as err:
        return {"error": {"type": "BusinessError", "code": err.code, "message": str(err)}}
