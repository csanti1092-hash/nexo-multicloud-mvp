"""Callback SAGA (conector 10): SQS Callback -> Step Functions SendTaskSuccess.

Sólo recibe PaymentConfirmed/PaymentRejected/RegistrationResult (regla
EventBridge). Tolera callbacks duplicados: si la ejecución ya cerró o el token
fue usado, verifica y hace ACK. El token nunca se registra en logs.
"""
from __future__ import annotations

import json

from ..common import config, ddb, events, obs, timeline

KIND = {"PaymentConfirmed": "PAY", "PaymentRejected": "PAY", "RegistrationResult": "REG"}
CLOSED = {"TaskTimedOut", "InvalidToken", "TaskDoesNotExist"}


def _sfn():
    import boto3
    return boto3.client("stepfunctions")


def handle(env: dict) -> None:
    kind = KIND[env["eventType"]]
    key = {"PK": f"{kind}#{env['aggregateId']}"}
    corr = ddb.table(config.TABLE_CORRELATION()).get_item(Key=key, ConsistentRead=True).get("Item")
    if not corr:
        raise RuntimeError("token_not_found_yet")  # la tarea aún no guardó el token: reintentar
    if corr.get("state") == "DONE":
        obs.metric("duplicate_suppressed", outcome="callback_duplicate", operation="callback")
        return
    output = {"eventType": env["eventType"], **env["data"]}
    try:
        _sfn().send_task_success(taskToken=corr["taskToken"], output=json.dumps(output))
    except Exception as exc:  # noqa: BLE001
        code = getattr(exc, "response", {}).get("Error", {}).get("Code")
        if code not in CLOSED:
            raise
        obs.warn("callback_on_closed_task", errorCode=code)
    ddb.table(config.TABLE_CORRELATION()).update_item(
        Key=key, UpdateExpression="SET #s = :d, callbackAt = :t", ExpressionAttributeNames={"#s": "state"},
        ExpressionAttributeValues={":d": "DONE", ":t": ddb.now_iso()})
    timeline.record("aws.callback", f"SendTaskSuccess ({env['eventType']})", "SUCCESS", event_id=env["eventId"])


def handler(event, context):
    failures = []
    for record in event.get("Records", []):
        try:
            env = events.validate(json.loads(record["body"])["detail"])
            obs.reset(env.get("correlationId"), env.get("traceparent"))
            obs.bind(component="aws.callback", eventId=env["eventId"])
            handle(env)
        except Exception as exc:  # noqa: BLE001
            obs.warn("callback_failed", errorType=type(exc).__name__, error=str(exc)[:120])
            failures.append({"itemIdentifier": record["messageId"]})
    return {"batchItemFailures": failures}
