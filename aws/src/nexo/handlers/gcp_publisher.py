"""Publicador GCP (F06, AC09; PAT03, PAT15 Federated Identity).

SQS GCP -> (WIF: AWS STS firmado -> Google STS -> SA publicador) -> Pub/Sub
``estudiante360-events``. El envelope viaja intacto (mismo eventId y
correlationId en ambas nubes); atributos Pub/Sub llevan eventType, correlationId
y traceparent. Sin claves JSON de cuentas de servicio.
"""
from __future__ import annotations

import base64
import json

from ..common import config, events, gcp_wif, obs, timeline
from ..common.http import TransientError, call

PROJECT = config.env("GCP_PROJECT_ID", "")
TOPIC = config.env("GCP_TOPIC_E360", "")
AUDIENCE = config.env("GCP_WIF_AUDIENCE", "")
PUBLISHER_SA = config.env("GCP_PUBLISHER_SA", "")


def publish(env: dict) -> str:
    token = gcp_wif.sa_access_token(AUDIENCE, PUBLISHER_SA)
    msg = {"data": base64.b64encode(json.dumps(env).encode()).decode(),
           "attributes": {"eventType": env["eventType"], "eventId": env["eventId"],
                          "correlationId": env.get("correlationId") or "", "traceparent": env.get("traceparent", ""),
                          "origin": "aws"}}
    with obs.Timer() as t:
        status, body = call("POST", f"https://pubsub.googleapis.com/v1/projects/{PROJECT}/topics/{TOPIC}:publish",
                            {"messages": [msg]}, {"Authorization": f"Bearer {token}"}, timeout=6)
    if status != 200:
        obs.error("pubsub_publish_failed", status=status, detail=str(body)[:200])
        raise TransientError(f"pubsub_{status}")
    message_id = body["messageIds"][0]
    timeline.record("aws.gcp-publisher", "WIF + Pub/Sub publish", "SUCCESS", duration_ms=t.ms,
                    event_id=env["eventId"], detail={"pubsubMessageId": message_id})
    timeline.record("gcp.pubsub-e360", "message accepted", "SUCCESS", event_id=env["eventId"],
                    source="provider-response", detail={"messageId": message_id})
    return message_id


def handler(event, context):
    failures = []
    if not (PROJECT and TOPIC and AUDIENCE and PUBLISHER_SA):
        obs.warn("gcp_publisher_not_configured")
    for record in event.get("Records", []):
        try:
            body = json.loads(record["body"])
            env = events.validate(body.get("detail", body))
            obs.reset(env.get("correlationId"), env.get("traceparent"))
            obs.bind(component="aws.gcp-publisher", eventId=env["eventId"])
            publish(env)
        except Exception as exc:  # noqa: BLE001
            obs.warn("gcp_publish_failed", errorType=type(exc).__name__, error=str(exc)[:160])
            failures.append({"itemIdentifier": record["messageId"]})
    return {"batchItemFailures": failures}
