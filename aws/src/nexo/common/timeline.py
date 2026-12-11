"""Hitos técnicos y de negocio para el Cloud Operations Dashboard (SPEC §8).

Cada hito se escribe con el componentId del Draw.io V3 (ver
``frontend/js/topology.js``). No se infieren spans ausentes: sólo se registra
lo que efectivamente ocurrió.
"""
from __future__ import annotations

import secrets

from . import config, ddb, obs

TIMELINE_TTL_S = 3 * 24 * 3600


def record(component_id: str, operation: str, state: str, *, correlation_id: str | None = None,
           origin: str = "real", attempt: int | None = None, duration_ms: int | None = None,
           error_code: str | None = None, event_id: str | None = None, source: str = "business-event",
           detail: dict | None = None) -> None:
    ctx = obs.context()
    cid = correlation_id or ctx.get("correlationId")
    if not cid:
        return
    ts = ddb.now_iso()
    item = {
        "PK": cid,
        "SK": f"{ts}#{secrets.token_hex(3)}",
        "componentId": component_id, "operation": operation, "state": state,
        "origin": origin, "attempt": attempt, "durationMs": duration_ms,
        "errorCode": error_code, "eventId": event_id, "source": source,
        "traceId": ctx.get("traceId"), "spanId": ctx.get("spanId"),
        "observedAt": ts, "detail": detail, "expiresAt": ddb.epoch() + TIMELINE_TTL_S,
    }
    try:
        ddb.table(config.TABLE_TIMELINE()).put_item(Item=ddb.to_ddb(item))
    except Exception as exc:  # noqa: BLE001 - la telemetría nunca rompe el flujo
        obs.warn("timeline_write_failed", errorType=type(exc).__name__)
