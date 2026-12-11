"""Idempotencia persistente (SPEC §4 I-01 regla 3, PAT08).

- mismo key + mismo payload -> resultado anterior
- mismo key + payload distinto -> 409 CONFLICT
- consumidores: ``consumer#eventId`` con escritura condicional.
"""
from __future__ import annotations

import hashlib
import json

from . import config, ddb
from .http import ApiError

IDEM_TTL_S = 24 * 3600


def payload_hash(payload: dict) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def begin(actor: str, operation: str, key: str | None, payload: dict) -> dict | None:
    """Registra la clave. Devuelve el resultado previo si ya existía (replay)."""
    if not key or len(key) > 128:
        raise ApiError("BAD_REQUEST", "Header Idempotency-Key requerido (<=128 caracteres)")
    pk = f"{actor}#{operation}#{key}"
    h = payload_hash(payload)
    tbl = ddb.table(config.TABLE_IDEMPOTENCY())
    try:
        tbl.put_item(
            Item={"PK": pk, "payloadHash": h, "status": "IN_PROGRESS", "createdAt": ddb.now_iso(),
                  "expiresAt": ddb.epoch() + IDEM_TTL_S},
            ConditionExpression="attribute_not_exists(PK)",
        )
        return None
    except Exception as exc:  # noqa: BLE001
        if not ddb.is_conditional_failure(exc):
            raise
    prev = ddb.from_ddb(tbl.get_item(Key={"PK": pk}, ConsistentRead=True).get("Item") or {})
    if prev.get("payloadHash") != h:
        raise ApiError("CONFLICT", "Idempotency-Key reutilizada con un payload distinto")
    if prev.get("status") == "DONE":
        return prev.get("result") or {}
    raise ApiError("CONFLICT", "Operación en curso con la misma Idempotency-Key", retryable=True)


def complete(actor: str, operation: str, key: str, result: dict) -> None:
    ddb.table(config.TABLE_IDEMPOTENCY()).update_item(
        Key={"PK": f"{actor}#{operation}#{key}"},
        UpdateExpression="SET #s = :d, #r = :r",
        ExpressionAttributeNames={"#s": "status", "#r": "result"},
        ExpressionAttributeValues={":d": "DONE", ":r": ddb.to_ddb(result)},
    )


def abort(actor: str, operation: str, key: str) -> None:
    ddb.table(config.TABLE_IDEMPOTENCY()).delete_item(Key={"PK": f"{actor}#{operation}#{key}"})


def consumer_once(consumer: str, event_id: str) -> bool:
    """True si es la primera vez que ``consumer`` procesa ``event_id``."""
    try:
        ddb.table(config.TABLE_IDEMPOTENCY()).put_item(
            Item={"PK": f"DEDUPE#{consumer}#{event_id}", "processedAt": ddb.now_iso(),
                  "expiresAt": ddb.epoch() + 7 * IDEM_TTL_S},
            ConditionExpression="attribute_not_exists(PK)",
        )
        return True
    except Exception as exc:  # noqa: BLE001
        if ddb.is_conditional_failure(exc):
            return False
        raise


def dedupe_tx(consumer: str, event_id: str) -> dict:
    """Ítem de dedupe para incluir en la misma TransactWrite que el efecto."""
    return ddb.put_tx(config.TABLE_IDEMPOTENCY(),
                      {"PK": f"DEDUPE#{consumer}#{event_id}", "processedAt": ddb.now_iso(),
                       "expiresAt": ddb.epoch() + 7 * IDEM_TTL_S},
                      "attribute_not_exists(PK)")
