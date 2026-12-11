"""Gestión Matrícula (F02-F05; PAT02, PAT06, PAT12).

- ``register`` (``waitForTaskToken``): token -> Correlation; PAID ->
  PENDING_REGISTRATION; comando RegisterEnrollment a SQS Registro.
- ``result`` (SQS Resultado): ENROLLED (outbox EnrollmentConfirmed +
  RegistrationResult) o REJECTED -> COMPENSATING.
- ``manual_review``: timeout/catch de Step Functions cuando no hay certeza.
"""
from __future__ import annotations

import json

from ..common import config, ddb, domain, events, idempotency, obs, timeline


def _sqs():
    import boto3
    return boto3.client("sqs")


def register(event: dict) -> dict:
    req = domain.load(event["requestId"])
    ddb.table(config.TABLE_CORRELATION()).put_item(Item={
        "PK": f"REG#{req['requestId']}", "requestId": req["requestId"], "taskToken": event["taskToken"],
        "state": "WAITING", "createdAt": ddb.now_iso(), "expiresAt": ddb.epoch() + 7200})
    register_id = "RG-" + req["requestId"]
    if req["status"] == "PAID":
        req = domain.transition(req, "PENDING_REGISTRATION", updates={"registerId": register_id},
                                domain=("REGISTRATION", {"registerId": register_id}), source="gestion-matricula",
                                note="Pago confirmado. Matrícula en procesamiento.")
    elif req["status"] != "PENDING_REGISTRATION":
        return {"outcome": req["status"]}
    cmd = events.envelope("RegisterEnrollment", "gestion-matricula", req["requestId"], int(req["version"]), {
        "registerId": register_id, "reservationId": req["reservationId"], "studentId": req["studentId"],
        "sectionIds": req["sectionIds"], "runId": req.get("runId")},
        correlation_id=req.get("correlationId"), event_id=f"cmd-register-{req['requestId']}")
    _sqs().send_message(QueueUrl=config.env("QUEUE_REGISTRATION_URL"), MessageBody=json.dumps(cmd),
                        MessageAttributes={"traceparent": {"DataType": "String", "StringValue": obs.traceparent()},
                                           "correlationId": {"DataType": "String",
                                                             "StringValue": req.get("correlationId") or "-"}})
    timeline.record("aws.registration", "enqueue RegisterEnrollment", "SUCCESS", event_id=cmd["eventId"])
    return {"outcome": "COMMAND_SENT", "registerId": register_id}


def result_one(env: dict) -> None:
    data = env["data"]
    request_id = data["registerId"].removeprefix("RG-")
    req = domain.load(request_id)
    obs.bind(requestId=request_id, correlationId=req.get("correlationId"), eventId=env["eventId"])
    outcome = data["result"]
    if req["status"] in domain.TERMINAL or req["status"] == "COMPENSATING":
        obs.metric("duplicate_suppressed", outcome="late_result", operation="registration_result")
        return  # ENROLLED no retrocede por evento tardío
    if outcome == "ENROLLED":
        enr_items = [ddb.put_tx(config.TABLE_TXN(), {
            "PK": f"STU#{req['studentId']}", "SK": f"ENR#{req['term']}#{s['sectionId']}", "entity": "ENROLLMENT",
            "requestId": request_id, "registerId": data["registerId"], "sectionId": s["sectionId"],
            "name": s.get("name"), "credits": s.get("credits"), "schedule": s.get("schedule"),
            "enrolledAt": ddb.now_iso()}) for s in req.get("sections", [])]
        res_state = ddb.from_ddb(ddb.table(config.TABLE_TXN()).get_item(
            Key={"PK": f"REQ#{request_id}", "SK": "RESERVATION"}).get("Item") or {})
        domain.transition(req, "ENROLLED", domain=("REGISTRATION", {"registerId": data["registerId"],
                                                                    "result": "ENROLLED"}),
                          emit=[("EnrollmentConfirmed", {"studentId": req["studentId"],
                                                         "registrationId": data["registerId"],
                                                         "term": req["term"],
                                                         "sections": res_state.get("sections", [])}),
                                ("RegistrationResult", {"registerId": data["registerId"], "result": "ENROLLED"})],
                          extra_tx=enr_items + [idempotency.dedupe_tx("registration-result", env["eventId"])],
                          source="gestion-matricula")
        obs.metric("enrollment_completed", outcome="enrolled")
        timeline.record("aws.registration", "ENROLLED", "SUCCESS", event_id=env["eventId"])
    elif outcome == "REJECTED":
        domain.transition(req, "COMPENSATING", updates={"reason": data.get("reason", "REGISTRATION_REJECTED")},
                          domain=("REGISTRATION", {"registerId": data["registerId"], "result": "REJECTED"}),
                          emit=[("EnrollmentRejected", {"studentId": req["studentId"],
                                                        "reason": data.get("reason")}),
                                ("RegistrationResult", {"registerId": data["registerId"], "result": "REJECTED"})],
                          extra_tx=[idempotency.dedupe_tx("registration-result", env["eventId"])],
                          source="gestion-matricula", note="Rechazo definitivo confirmado por Core")
        timeline.record("aws.registration", "REJECTED", "COMPENSATING", event_id=env["eventId"])


def result(event: dict) -> dict:
    failures = []
    for record in event.get("Records", []):
        try:
            env = events.validate(json.loads(record["body"]))
            obs.reset(env.get("correlationId"), env.get("traceparent"))
            obs.bind(component="aws.registration")
            result_one(env)
        except domain.TransitionConflict:
            obs.metric("duplicate_suppressed", outcome="conflict", operation="registration_result")
        except Exception as exc:  # noqa: BLE001
            if ddb.is_conditional_failure(exc):
                continue  # dedupe: ya procesado
            obs.error("registration_result_failed", errorType=type(exc).__name__)
            failures.append({"itemIdentifier": record["messageId"]})
    return {"batchItemFailures": failures}


def manual_review(event: dict) -> dict:
    req = domain.load(event["requestId"])
    if req["status"] in domain.TERMINAL:
        return {"outcome": req["status"]}
    domain.transition(req, "MANUAL_REVIEW", updates={"reason": event.get("reason", "UNCERTAIN_RESULT")},
                      emit=[("EnrollmentManualReview", {"studentId": req["studentId"],
                                                        "reason": event.get("reason", "UNCERTAIN_RESULT")})],
                      source="gestion-matricula", note="Sin certeza del registro: revisión manual, sin reversa ciega")
    obs.metric("enrollment_completed", outcome="manual_review")
    timeline.record("aws.registration", "MANUAL_REVIEW", "ERROR", error_code=event.get("reason"))
    return {"outcome": "MANUAL_REVIEW"}


def handler(event, context):
    if "Records" in event:
        return result(event)
    obs.reset(event.get("correlationId"))
    obs.bind(component="aws.registration", requestId=event.get("requestId"))
    if event["action"] == "register":
        return register(event)
    if event["action"] == "manual_review":
        return manual_review(event)
    raise ValueError(event["action"])
