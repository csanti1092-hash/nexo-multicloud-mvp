"""Gestión Pagos (F02/F04; PAT02, PAT08, PAT09).

- ``create_order`` (Step Functions ``waitForTaskToken``): guarda el taskToken en la
  tabla Correlation (separada de lecturas del portal) y crea la orden idempotente.
- ``confirm`` (SQS Confirmación): webhook validado -> PAID + outbox PaymentConfirmed
  en una sola transacción con dedupe del eventId del proveedor.
- ``refund`` / ``mark_refunded``: compensación; REFUNDED sólo tras confirmación.
"""
from __future__ import annotations

import json

from ..common import aws_http, config, ddb, domain, idempotency, obs, timeline
from ..common.http import TransientError


def _save_token(kind: str, req: dict, token: str, timeout_s: int) -> None:
    ddb.table(config.TABLE_CORRELATION()).put_item(Item={
        "PK": f"{kind}#{req['requestId']}", "requestId": req["requestId"], "taskToken": token,
        "state": "WAITING", "createdAt": ddb.now_iso(), "expiresAt": ddb.epoch() + timeout_s + 3600})


def create_order(event: dict) -> dict:
    req = domain.load(event["requestId"])
    _save_token("PAY", req, event["taskToken"], config.env_int("PAYMENT_TIMEOUT_SECONDS", 180))
    if req["status"] not in ("RESERVED", "PAYMENT_PENDING"):
        return {"outcome": req["status"]}
    order_id = "PO-" + req["requestId"]
    order = aws_http.invoke("API_PAGOS_FN", "create_order", {
        "paymentOrderId": order_id, "amountCents": int(req["amount"]), "requestId": req["requestId"],
        "studentId": req["studentId"], "runId": req.get("runId"),
        "callbackUrl": config.env("WEBHOOK_URL", "")})
    if req["status"] == "RESERVED":
        domain.transition(req, "PAYMENT_PENDING", updates={"orderId": order_id},
                          domain=("PAYMENT", {"orderId": order_id, "amount": int(req["amount"]),
                                              "providerStatus": order.get("status")}),
                          source="gestion-pagos")
    timeline.record("aws.payments", "create_order", "SUCCESS", detail={"orderId": order_id})
    return {"outcome": "ORDER_CREATED", "orderId": order_id}


def confirm_one(msg: dict) -> None:
    """Procesa un evento de pago firmado ya validado por Webhook Pagos."""
    evt = msg
    order_id = evt["paymentOrderId"]
    request_id = order_id.removeprefix("PO-")
    req = domain.load(request_id)
    obs.bind(requestId=request_id, eventId=evt["providerEventId"])
    if req is None:
        obs.warn("payment_for_unknown_request")
        return
    obs.bind(correlationId=req.get("correlationId"))
    if evt.get("status") != "CAPTURED":
        timeline.record("aws.payments", "webhook", "REJECTED", error_code=evt.get("status"))
        return
    if int(evt["amountCents"]) != int(req["amount"]) or evt.get("currency") != "PEN":
        obs.error("payment_amount_mismatch")
        timeline.record("aws.payments", "webhook", "ERROR", error_code="AMOUNT_MISMATCH")
        return
    if req["status"] != "PAYMENT_PENDING":
        obs.metric("duplicate_suppressed", outcome="webhook_duplicate", operation="confirm")
        timeline.record("aws.payments", "webhook (duplicado)", "SUCCESS", detail={"duplicate": True},
                        event_id=evt["providerEventId"])
        if req["status"] == "REJECTED" and req.get("reason") == "RESERVATION_EXPIRED":
            _late_refund(req, evt)
        return
    try:
        domain.transition(req, "PAID", updates={"paymentId": evt["paymentId"]},
                          domain=("PAYMENT", {"orderId": order_id, "paymentId": evt["paymentId"],
                                              "amount": int(evt["amountCents"]), "providerStatus": "CAPTURED"}),
                          emit=[("PaymentConfirmed", {"orderId": order_id, "paymentId": evt["paymentId"],
                                                      "status": "CAPTURED", "amountCents": int(evt["amountCents"]),
                                                      "currency": "PEN", "studentId": req["studentId"]})],
                          extra_tx=[idempotency.dedupe_tx("payments-confirm", evt["providerEventId"])],
                          source="gestion-pagos")
    except domain.TransitionConflict:
        obs.metric("duplicate_suppressed", outcome="race", operation="confirm")
        return
    except Exception as exc:  # noqa: BLE001
        if ddb.is_conditional_failure(exc):
            obs.metric("duplicate_suppressed", outcome="dedupe", operation="confirm")
            return
        raise
    obs.metric("payment_captures", outcome="confirmed")
    timeline.record("aws.payments", "PAID", "SUCCESS", event_id=evt["providerEventId"])
    # Proteger reserva mientras el resultado académico sea incierto + libro financiero
    aws_http.invoke("API_ACADEMICA_FN", "protect", {"reservationId": req["reservationId"], "runId": req.get("runId")})
    aws_http.invoke("API_ACADEMICA_FN", "ledger", {"runId": req.get("runId"), "entry": {
        "entryId": f"PAY-{evt['paymentId']}", "type": "PAYMENT", "studentId": req["studentId"],
        "amountCents": int(evt["amountCents"]), "reference": order_id}})


def _late_refund(req: dict, evt: dict) -> None:
    aws_http.invoke("API_PAGOS_FN", "refund", {"paymentOrderId": evt["paymentOrderId"],
                                               "refundId": "RF-LATE-" + req["requestId"],
                                               "amountCents": int(evt["amountCents"]),
                                               "reason": "RESERVATION_EXPIRED", "runId": req.get("runId")})
    timeline.record("aws.payments", "late_refund", "COMPENSATED")


def confirm(event: dict) -> dict:
    """SQS Confirmación (batch con ReportBatchItemFailures)."""
    failures = []
    for record in event.get("Records", []):
        try:
            body = json.loads(record["body"])
            obs.reset(body.get("correlationId"), (record.get("messageAttributes") or {}).get(
                "traceparent", {}).get("stringValue"))
            obs.bind(component="aws.payments")
            confirm_one(body)
        except Exception as exc:  # noqa: BLE001
            obs.error("confirm_failed", errorType=type(exc).__name__)
            failures.append({"itemIdentifier": record["messageId"]})
    return {"batchItemFailures": failures}


def refund(event: dict) -> dict:
    req = domain.load(event["requestId"])
    order = aws_http.invoke("API_PAGOS_FN", "refund", {
        "paymentOrderId": req["orderId"], "refundId": "RF-" + req["requestId"],
        "amountCents": int(req["amount"]), "reason": req.get("reason", "REGISTRATION_REJECTED"),
        "runId": req.get("runId")})
    if order.get("status") != "REFUNDED":
        raise TransientError("refund_not_confirmed")  # no se marca REFUNDED sin confirmación
    aws_http.invoke("API_ACADEMICA_FN", "ledger", {"runId": req.get("runId"), "entry": {
        "entryId": f"RF-{req['requestId']}", "type": "REFUND", "studentId": req["studentId"],
        "amountCents": -int(req["amount"]), "reference": req["orderId"]}})
    timeline.record("aws.payments", "refund", "COMPENSATED", detail={"refundId": order.get("refundId")})
    return {"outcome": "REFUND_CONFIRMED", "refundId": order.get("refundId")}


def reconcile(event: dict) -> dict:
    """Pago capturado sin webhook procesado: consultar por ID antes de decidir (SPEC §4 regla 4)."""
    req = domain.load(event["requestId"])
    if req["status"] != "PAYMENT_PENDING":
        return {"outcome": req["status"]}
    order = aws_http.invoke("API_PAGOS_FN", "get_order", {"paymentOrderId": req["orderId"], "runId": req.get("runId")})
    if order.get("status") != "CAPTURED":
        return {"outcome": "NOT_CAPTURED"}
    confirm_one({"providerEventId": f"reconcile-{req['orderId']}", "paymentOrderId": req["orderId"],
                 "paymentId": order.get("paymentId"), "status": "CAPTURED",
                 "amountCents": int(order["amountCents"]), "currency": order.get("currency", "PEN")})
    timeline.record("aws.payments", "reconcile (consulta por orderId)", "SUCCESS")
    return {"outcome": domain.load(event["requestId"])["status"]}


def mark_refunded(event: dict) -> dict:
    req = domain.load(event["requestId"])
    domain.transition(req, "REFUNDED", emit=[("PaymentRefunded", {
        "orderId": req["orderId"], "refundId": "RF-" + req["requestId"], "studentId": req["studentId"],
        "amountCents": int(req["amount"])})], source="gestion-pagos")
    obs.metric("enrollment_completed", outcome="refunded")
    return {"outcome": "REFUNDED"}


def handler(event, context):
    if "Records" in event:
        return confirm(event)
    obs.reset(event.get("correlationId"))
    obs.bind(component="aws.payments", requestId=event.get("requestId"))
    action = event["action"]
    if action == "create_order":
        return create_order(event)
    if action == "refund":
        return refund(event)
    if action == "mark_refunded":
        return mark_refunded(event)
    if action == "reconcile":
        return reconcile(event)
    raise ValueError(action)
