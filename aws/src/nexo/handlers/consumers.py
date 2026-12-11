"""Consumidores EventBridge -> SQS: Proyector CQRS, Trazabilidad e Integración LMS.

- Proyector CQRS (conector 09, PAT01/PAT13): actualiza cupo ABSOLUTO por versión
  del Core; un evento repetido o viejo no vuelve a restar (AC08).
- Trazabilidad: persiste hitos de negocio correlacionados (DS-07).
- Integración LMS: upsert idempotente por registerId en LMS mock (F05, AC08).
"""
from __future__ import annotations

import json

from ..common import config, ddb, events, idempotency, obs, timeline
from ..common.aws_http import signed_call
from ..common.http import TransientError

COMPONENT_BY_EVENT = {
    "EnrollmentRequested": "aws.saga-start", "ReservationCreated": "aws.reservations",
    "ReservationReleased": "aws.reservations", "PaymentConfirmed": "aws.payments",
    "PaymentRefunded": "aws.payments", "RegistrationResult": "aws.registration",
    "EnrollmentConfirmed": "aws.registration", "EnrollmentRejected": "aws.registration",
    "EnrollmentManualReview": "aws.registration",
}


def _records(event):
    for record in event.get("Records", []):
        body = json.loads(record["body"])
        env = events.validate(body.get("detail", body))
        obs.reset(env.get("correlationId"), env.get("traceparent"))
        obs.bind(eventId=env["eventId"], eventType=env["eventType"])
        yield record, env


def _batch(event, fn, component):
    failures = []
    for record, env in _records(event):
        obs.bind(component=component)
        try:
            fn(env)
        except Exception as exc:  # noqa: BLE001
            obs.warn("consumer_failed", errorType=type(exc).__name__)
            failures.append({"itemIdentifier": record["messageId"]})
    return {"batchItemFailures": failures}


# ------------------------------------------------------------------ Proyector CQRS
def project(env: dict) -> None:
    term = env["data"].get("term") or config.env("DEFAULT_TERM", "2027-I")
    tbl = ddb.table(config.TABLE_OFFER())
    applied = 0
    for s in env["data"].get("sections", []):
        if "availableSeats" not in s:
            continue
        try:
            tbl.update_item(
                Key={"term": term, "sectionId": s["sectionId"]},
                UpdateExpression="SET availableSeats = :a, sourceVersion = :v, asOf = :t, projectedFrom = :e",
                ConditionExpression="attribute_exists(sectionId) AND sourceVersion < :v",
                ExpressionAttributeValues={":a": int(s["availableSeats"]), ":v": int(s["version"]),
                                           ":t": ddb.now_iso(), ":e": env["eventId"]})
            applied += 1
        except Exception as exc:  # noqa: BLE001
            if not ddb.is_conditional_failure(exc):
                raise
    timeline.record("aws.cqrs-projector", f"project {env['eventType']}", "SUCCESS", event_id=env["eventId"],
                    detail={"applied": applied, "ignoredByVersion": len(env["data"].get("sections", [])) - applied})


def projector_handler(event, context):
    return _batch(event, project, "aws.cqrs-projector")


# ------------------------------------------------------------------ Trazabilidad
def trace(env: dict) -> None:
    state = {"EnrollmentRejected": "REJECTED", "EnrollmentManualReview": "ERROR",
             "ReservationReleased": "COMPENSATED", "PaymentRefunded": "COMPENSATED"}.get(env["eventType"], "SUCCESS")
    timeline.record(COMPONENT_BY_EVENT.get(env["eventType"], "aws.eventbridge"), env["eventType"], state,
                    event_id=env["eventId"], source="business-event",
                    detail={"aggregateId": env["aggregateId"], "aggregateVersion": env["aggregateVersion"]})


def trace_handler(event, context):
    return _batch(event, trace, "aws.trace")


# ------------------------------------------------------------------ Integración LMS
def lms(env: dict) -> None:
    if env["eventType"] != "EnrollmentConfirmed":
        return
    data = env["data"]
    with obs.Timer() as t:
        status, body = signed_call("PUT", f"{config.env('MOCKS_BASE_URL')}/mock/lms/enrollments/{data['registrationId']}",
                                   {"studentId": data["studentId"], "term": data.get("term"),
                                    "sectionIds": [s["sectionId"] for s in data.get("sections", [])],
                                    "eventId": env["eventId"]})
    if status >= 500:
        raise TransientError(f"lms_{status}")
    timeline.record("mock.lms", "PUT /enrollments (upsert)", "SUCCESS" if status < 400 else "ERROR",
                    origin="mock", duration_ms=t.ms, event_id=env["eventId"])
    # El upsert es idempotente por registerId; el dedupe sólo mide reentregas
    if not idempotency.consumer_once("lms-integration", env["eventId"]):
        obs.metric("duplicate_suppressed", outcome="lms_redelivery", operation="lms")
    timeline.record("aws.lms-integration", "sync LMS", "SUCCESS", event_id=env["eventId"])


def lms_handler(event, context):
    return _batch(event, lms, "aws.lms-integration")
