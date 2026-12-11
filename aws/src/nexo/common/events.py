"""Envelope de eventos versionado (SPEC §6.2) y registros Outbox (PAT04)."""
from __future__ import annotations

import json

from . import ddb, obs

SCHEMA_VERSION = 1
REQUIRED = ("schemaVersion", "eventId", "eventType", "source", "occurredAt",
            "correlationId", "aggregateId", "aggregateVersion", "data")
OUTBOX_RETENTION_S = 7 * 24 * 3600

# Eventos que reanudan la SAGA (SQS Callback); el resto va a proyecciones.
CALLBACK_EVENTS = {"PaymentConfirmed", "PaymentRejected", "RegistrationResult"}
FORBIDDEN_KEYS = {"taskToken", "password", "dni", "secret"}


def envelope(event_type: str, source: str, aggregate_id: str, aggregate_version: int,
             data: dict, correlation_id: str | None = None, causation_id: str | None = None,
             event_id: str | None = None) -> dict:
    ctx = obs.context()
    _assert_clean(data)
    return {
        "schemaVersion": SCHEMA_VERSION,
        # eventId determinista: el mismo para reintentos de la misma transición
        "eventId": event_id or f"evt-{event_type}-{aggregate_id}-v{aggregate_version}",
        "eventType": event_type,
        "source": source,
        "occurredAt": ddb.now_iso(),
        "correlationId": correlation_id or ctx.get("correlationId"),
        "causationId": causation_id,
        "aggregateId": aggregate_id,
        "aggregateVersion": aggregate_version,
        "traceparent": obs.traceparent(),
        "data": data,
    }


def _assert_clean(data, path="data"):
    if isinstance(data, dict):
        for k, v in data.items():
            if k in FORBIDDEN_KEYS:
                raise ValueError(f"Campo prohibido en evento: {path}.{k}")
            _assert_clean(v, f"{path}.{k}")
    elif isinstance(data, list):
        for i, v in enumerate(data):
            _assert_clean(v, f"{path}[{i}]")


def validate(env: dict) -> dict:
    missing = [k for k in REQUIRED if k not in env]
    if missing:
        raise ValueError(f"Envelope inválido, faltan: {missing}")
    if env["schemaVersion"] != SCHEMA_VERSION:
        raise ValueError("schemaVersion no soportada")
    return env


def outbox_item(env: dict) -> dict:
    return {
        "PK": f"OUTBOX#{env['eventId']}", "SK": "EVT", "entity": "OUTBOX",
        "eventId": env["eventId"], "eventType": env["eventType"],
        "envelope": json.dumps(env), "createdAt": env["occurredAt"],
        "correlationId": env.get("correlationId"),
        "ttl": ddb.epoch() + OUTBOX_RETENTION_S,
    }


def outbox_put(table_name: str, env: dict) -> dict:
    # attribute_not_exists: misma transición reintentada no duplica el outbox
    return ddb.put_tx(table_name, outbox_item(env), "attribute_not_exists(PK)")
