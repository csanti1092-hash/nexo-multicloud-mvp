"""I-02/I-03: riesgo (AC11), identidad y versión (AC10), completitud (AC13), push Pub/Sub."""
import base64
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

from nexo_gcp import domain  # noqa: E402


def sig(value, source="x"):
    return {"value": value, "source": source, "observedAt": "2026-12-11T00:00:00Z"}


def test_risk_alto_100():
    r = domain.evaluate_risk({"lms_days_without_access": sig(9, "lms"), "overdue_debt_cents": sig(15000, "finance"),
                              "withdrawal_request": sig("OPEN", "support")})
    assert (r["riskScore"], r["riskLevel"], r["riskFlags"]) == (100, "ALTO", [])
    assert {f["factor"] for f in r["factors"] if f["applied"]} == {"LMS_INACTIVITY", "OVERDUE_DEBT", "WITHDRAWAL_OPEN"}


def test_missing_data_is_incomplete_not_zero():
    r = domain.evaluate_risk({"lms_days_without_access": sig(9)})
    assert r["riskScore"] == 40 and r["riskLevel"] == "MEDIO"
    assert r["riskFlags"] == ["INCOMPLETE"] and set(r["missingSignals"]) == {"overdue_debt_cents", "withdrawal_request"}


def test_thresholds():
    assert domain.evaluate_risk({"lms_days_without_access": sig(6), "overdue_debt_cents": sig(0),
                                 "withdrawal_request": sig("CLOSED")})["riskLevel"] == "BAJO"


def test_identity_never_merges_unconfirmed():
    assert domain.resolve_identity(None) == (None, "UNKNOWN_IDENTITY")
    assert domain.resolve_identity({"studentId": "NX-001", "confirmed": False})[1] == "AMBIGUOUS_UNCONFIRMED_MAPPING"
    assert domain.resolve_identity({"studentId": "NX-001", "confirmed": True}) == ("NX-001", None)


def test_old_event_does_not_overwrite():
    current = {"sourceVersion": 2, "observedAt": "2026-12-11T00:00:00Z"}
    assert not domain.is_newer(current, {"sourceVersion": 1, "observedAt": "2026-12-04T00:00:00Z"})
    assert domain.is_newer(current, {"sourceVersion": 3, "observedAt": "2026-12-01T00:00:00Z"})
    assert domain.is_newer(None, {"sourceVersion": 1})


def test_push_decode_and_aws_event_mapping():
    env = {"schemaVersion": 1, "eventId": "evt-EnrollmentConfirmed-REQ-1-v7", "eventType": "EnrollmentConfirmed",
           "source": "gestion-matricula", "occurredAt": "2026-12-11T20:00:00Z", "correlationId": "COR-1",
           "aggregateId": "REQ-1", "aggregateVersion": 7,
           "data": {"studentId": "NX-001", "registrationId": "RG-REQ-1", "term": "2027-I",
                    "sections": [{"sectionId": "SEC-101"}]}}
    body = {"message": {"data": base64.b64encode(json.dumps(env).encode()).decode(), "attributes": {"origin": "aws"}}}
    decoded, attrs = domain.decode_push(body)
    assert decoded["eventId"] == env["eventId"] and attrs["origin"] == "aws"  # mismo eventId en dos nubes
    sigs = domain.signals_from_aws_event(decoded)
    assert sigs[0]["signalType"] == "enrollment_status" and sigs[0]["externalId"] == "NX-001"


def test_evidence_completeness_explicit_missing():
    items = [{"source": "lms", "kind": "activity", "status": "CUSTODIED"}]
    c = domain.evidence_completeness(items)
    assert c["status"] == "INCOMPLETE" and {"source": "support", "kind": "claim"} in c["missing"]
