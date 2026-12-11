"""Procesador Registro (F03/F04; PAT06 Load Leveling, PAT07 Retry, PAT16 DLQ).

Consume SQS Registro (concurrencia máxima acotada en el event source mapping).
Algoritmo por mensaje (DS-02):
1. Consultar ``GET /registrations/{registerId}`` (evita doble registro si la
   respuesta anterior se perdió, AC05).
2. Si no existe -> ``POST /registrations``.
3. 5xx/timeout -> reintento: visibilidad 2, 4, 8 s (+jitter) y fallo parcial del
   batch. Tras 5 recepciones SQS mueve el mensaje a la DLQ y Step Functions pasa
   a MANUAL_REVIEW por timeout (sin reversa ciega).
4. Resultado definitivo -> SQS Resultado (RegistrationResult).
"""
from __future__ import annotations

import json
import random

from ..common import config, events, obs, timeline
from ..common.aws_http import signed_call

BASE = config.env("MOCKS_BASE_URL", "")
BACKOFF = [2, 4, 8, 16, 30]


def _sqs():
    import boto3
    return boto3.client("sqs")


def _send_result(cmd: dict, result: str, reason: str | None = None) -> None:
    data = cmd["data"]
    env = events.envelope("RegistrationResult", "procesador-registro", cmd["aggregateId"],
                          int(cmd["aggregateVersion"]), {"registerId": data["registerId"], "result": result,
                                                         "reason": reason},
                          correlation_id=cmd.get("correlationId"), causation_id=cmd["eventId"],
                          event_id=f"evt-RegistrationResult-{data['registerId']}")
    _sqs().send_message(QueueUrl=config.env("QUEUE_RESULT_URL"), MessageBody=json.dumps(env))


def process(cmd: dict, attempt: int) -> str:
    data = cmd["data"]
    run_hdr = {"X-Run-Id": data["runId"]} if data.get("runId") else None
    url = f"{BASE}/mock/core/registrations"
    with obs.Timer() as t:
        status, body = signed_call("GET", f"{url}/{data['registerId']}", None, extra_headers=run_hdr)
        if status == 404:
            status, body = signed_call("POST", url, {"registerId": data["registerId"],
                                                     "reservationId": data["reservationId"],
                                                     "studentId": data["studentId"],
                                                     "sectionIds": data["sectionIds"]}, extra_headers=run_hdr)
    if status in (200, 201) and (body or {}).get("status") == "REGISTERED":
        timeline.record("aws.registration-processor", "register", "SUCCESS", attempt=attempt, duration_ms=t.ms)
        _send_result(cmd, "ENROLLED")
        return "ENROLLED"
    if status in (200, 422) and (body or {}).get("status") == "REJECTED":
        timeline.record("aws.registration-processor", "register", "REJECTED", attempt=attempt,
                        error_code=body.get("reason"))
        _send_result(cmd, "REJECTED", body.get("reason"))
        return "REJECTED"
    timeline.record("aws.registration-processor", "register", "RETRYING", attempt=attempt, duration_ms=t.ms,
                    error_code=(body or {}).get("code", str(status)) if isinstance(body, dict) else str(status))
    obs.metric("registration_retries", outcome="transient")
    raise RuntimeError(f"core_transient_{status}")


def handler(event, context):
    failures = []
    for record in event.get("Records", []):
        attempt = int(record.get("attributes", {}).get("ApproximateReceiveCount", "1"))
        try:
            cmd = events.validate(json.loads(record["body"]))
            obs.reset(cmd.get("correlationId"), cmd.get("traceparent"))
            obs.bind(component="aws.registration-processor", attempt=attempt, eventId=cmd["eventId"])
            process(cmd, attempt)
        except Exception as exc:  # noqa: BLE001
            obs.warn("registration_attempt_failed", errorType=type(exc).__name__, attempt=attempt)
            obs.metric("registration_errors", outcome="retry")
            delay = BACKOFF[min(attempt - 1, len(BACKOFF) - 1)] + random.randint(0, 1)  # noqa: S311
            try:
                _sqs().change_message_visibility(QueueUrl=config.env("QUEUE_REGISTRATION_URL"),
                                                 ReceiptHandle=record["receiptHandle"], VisibilityTimeout=delay)
            except Exception as vis_exc:  # noqa: BLE001
                obs.warn("change_visibility_failed", errorType=type(vis_exc).__name__)
            failures.append({"itemIdentifier": record["messageId"]})
    return {"batchItemFailures": failures}
