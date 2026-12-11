"""Transiciones condicionadas + outbox atómico (PAT04, regla 5) e idempotencia (AC03)."""
import json

import pytest

from nexo.common import config, ddb, domain, events, idempotency
from nexo.common.http import ApiError


def _req(rid="REQ-1"):
    item = {"PK": f"REQ#{rid}", "SK": "META", "entity": "REQUEST", "requestId": rid, "studentId": "NX-001",
            "status": "RECEIVED", "version": 1, "correlationId": "COR-1", "term": "2027-I", "sectionIds": ["SEC-101"]}
    ddb.table(config.TABLE_TXN()).put_item(Item=item)
    return domain.load(rid)


def _outbox():
    items = ddb.table(config.TABLE_TXN()).scan()["Items"]
    return [json.loads(i["envelope"]) for i in items if i.get("entity") == "OUTBOX"]


def test_transition_writes_state_and_outbox_atomically(aws_tables):
    req = _req()
    req = domain.transition(req, "VALIDATED")
    req = domain.transition(req, "RESERVED", emit=[("ReservationCreated", {"sections": []})])
    stored = domain.load("REQ-1")
    assert stored["status"] == "RESERVED" and stored["version"] == 3
    out = _outbox()
    assert out[0]["eventId"] == "evt-ReservationCreated-REQ-1-v3"
    assert out[0]["correlationId"] == "COR-1"


def test_stale_version_conflict_and_idempotent_retry(aws_tables):
    req = _req()
    domain.transition(req, "VALIDATED")
    # Reintento con la copia vieja hacia el mismo destino -> idempotente
    assert domain.transition(req, "VALIDATED")["status"] == "VALIDATED"
    # Copia vieja hacia otro destino -> conflicto (no sobrescribe)
    with pytest.raises(domain.TransitionConflict):
        domain.transition(req, "REJECTED")


def test_enrolled_never_goes_back():
    assert not domain.can_transition("ENROLLED", "COMPENSATING")
    assert not domain.can_transition("PAID", "REFUNDED")  # REFUNDED sólo tras COMPENSATING
    assert domain.can_transition("PENDING_REGISTRATION", "MANUAL_REVIEW")


def test_idempotency_key_semantics(aws_tables):
    assert idempotency.begin("ana", "pay", "k1", {"a": 1}) is None
    idempotency.complete("ana", "pay", "k1", {"ok": True})
    assert idempotency.begin("ana", "pay", "k1", {"a": 1}) == {"ok": True}   # mismo payload -> replay
    with pytest.raises(ApiError) as exc:
        idempotency.begin("ana", "pay", "k1", {"a": 2})                       # payload distinto -> 409
    assert exc.value.status == 409
    assert idempotency.consumer_once("c", "e1") and not idempotency.consumer_once("c", "e1")


def test_event_envelope_rules():
    env = events.envelope("PaymentConfirmed", "gestion-pagos", "REQ-9", 4, {"orderId": "PO-REQ-9"},
                          correlation_id="COR-9")
    assert events.validate(env)["eventId"] == "evt-PaymentConfirmed-REQ-9-v4"
    with pytest.raises(ValueError):
        events.envelope("X", "s", "a", 1, {"nested": {"taskToken": "nope"}})
