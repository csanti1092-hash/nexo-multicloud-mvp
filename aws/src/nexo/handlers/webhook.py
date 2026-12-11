"""Webhook Pagos (conector 07/08 del Draw.io; SPEC §4 I-01 regla 7).

Ruta pública exclusiva ``POST /v1/webhooks/payments`` sin JWT de usuario,
autenticada por HMAC-SHA256 del cuerpo + timestamp (ventana ±300 s). Responde
202 **sólo después** de encolar de forma durable en SQS Confirmación.

Headers: ``X-Nexo-Timestamp`` (epoch s), ``X-Nexo-Signature`` = hex(HMAC(secret,
f"{timestamp}.{raw_body}")).
"""
from __future__ import annotations

import hashlib
import hmac
import json
import time

from ..common import config, obs, timeline
from ..common.http import ApiError, api_handler, headers, respond

WINDOW_S = 300
REQUIRED = ("providerEventId", "paymentOrderId", "paymentId", "status", "amountCents", "currency")


def signature(secret: str, timestamp: str, raw: str) -> str:
    return hmac.new(secret.encode(), f"{timestamp}.{raw}".encode(), hashlib.sha256).hexdigest()


def verify(secret: str, timestamp: str | None, sig: str | None, raw: str, now: int | None = None) -> None:
    if not timestamp or not sig:
        raise ApiError("UNAUTHENTICATED", "Firma ausente")
    try:
        ts = int(timestamp)
    except ValueError as exc:
        raise ApiError("UNAUTHENTICATED", "Timestamp inválido") from exc
    if abs((now or int(time.time())) - ts) > WINDOW_S:
        raise ApiError("UNAUTHENTICATED", "Timestamp fuera de ventana")
    if not hmac.compare_digest(signature(secret, timestamp, raw), sig):
        raise ApiError("UNAUTHENTICATED", "Firma inválida")


@api_handler
def handler(event, context):
    raw = event.get("body") or ""
    h = headers(event)
    secret = config.secret_json("INTEGRATION_SECRET_ARN")["webhookHmacSecret"]
    verify(secret, h.get("x-nexo-timestamp"), h.get("x-nexo-signature"), raw)
    body = json.loads(raw)
    missing = [k for k in REQUIRED if k not in body]
    if missing:
        raise ApiError("BAD_REQUEST", f"Campos faltantes: {missing}")
    obs.bind(correlationId=body.get("correlationId") or obs.context().get("correlationId"),
             eventId=body["providerEventId"], component="aws.webhook")
    import boto3
    boto3.client("sqs").send_message(
        QueueUrl=config.env("QUEUE_CONFIRMATION_URL"), MessageBody=json.dumps(body),
        MessageAttributes={"traceparent": {"DataType": "String", "StringValue": obs.traceparent()}})
    timeline.record("aws.webhook", "POST /webhooks/payments", "SUCCESS", event_id=body["providerEventId"],
                    correlation_id=body.get("correlationId"))
    return respond(202, {"accepted": True, "providerEventId": body["providerEventId"]})
