"""Azure · Pagos Digitales (SUP-02) + Atención y Reclamos — mocks con estado real.

Desplegado en Azure App Service (Linux) dentro del Resource Group asignado. Es
la "autoridad de pago/conciliación" del MVP (SPEC §4 I-01 regla 1):

- ``POST /api/payment-orders``             crear orden (idempotente por paymentOrderId)
- ``POST /api/payment-orders/{id}/capture`` capturar UNA sola vez (ETag) y enviar webhook firmado
- ``GET  /api/payment-orders/{id}``         consulta por ID (para decidir antes de reintentar)
- ``POST /api/refunds``                    reversa idempotente por refundId
- ``POST /api/payment-orders/{id}/redeliver`` reenvío controlado del webhook
- ``GET  /api/payments/signals``           conector 15 (I-02): estado de pagos por pagador
- ``GET  /api/support/signals|evidence``   Atención y Reclamos (conectores 17 y 21)
- ``GET  /api/admin/stats``                capturas efectivas (contador de cobros del escenario)

Autenticación: ``X-Api-Key`` (clave de pagos para AWS; clave de integración para
GCP, sólo lectura de señales/evidencias). Webhook saliente: HMAC-SHA256 del cuerpo
con timestamp (ventana ±300 s en el receptor).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time
import urllib.request
from pathlib import Path

from flask import Flask, jsonify, request
from store import Conflict, build_store

app = Flask(__name__)
STORE = build_store()
FIX = json.loads((Path(__file__).parent / "fixtures.json").read_text(encoding="utf-8"))
ORDERS, REFUNDS, EVENTS = "paymentorders", "refunds", "webhookevents"

if os.environ.get("APPLICATIONINSIGHTS_CONNECTION_STRING"):
    try:  # Azure Monitor OpenTelemetry (Application Insights)
        from azure.monitor.opentelemetry import configure_azure_monitor
        configure_azure_monitor()
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"severity": "WARNING", "message": "azure_monitor_disabled", "error": str(exc)}))


def log(message: str, **fields):
    print(json.dumps({"severity": fields.pop("severity", "INFO"), "message": message,
                      "service.name": "azure-pagos-digitales", "componentId": "azure.payments",
                      "correlationId": request.headers.get("X-Correlation-Id") if request else None, **fields}),
          flush=True)


def now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def run_id() -> str:
    return (request.headers.get("X-Run-Id") or "DEMO")[:64]


def err(code: str, message: str, status: int):
    return jsonify({"code": code, "message": message, "retryable": status >= 500}), status


@app.before_request
def auth():
    if request.path == "/healthz":
        return None
    key = request.headers.get("X-Api-Key", "")
    pay_key, int_key = os.environ.get("PAYMENTS_API_KEY", ""), os.environ.get("INTEGRATION_API_KEY", "")
    if pay_key and hmac.compare_digest(key, pay_key):
        request.environ["nexo.client"] = "aws-payments"
        return None
    readonly = request.method == "GET" and (request.path.startswith("/api/support/") or
                                            request.path.startswith("/api/payments/signals"))
    if int_key and readonly and hmac.compare_digest(key, int_key):
        request.environ["nexo.client"] = "gcp-integration"
        return None
    return err("UNAUTHENTICATED", "API key inválida", 401)


@app.get("/healthz")
def health():
    return {"status": "ok", "service": "azure-pagos-digitales", "store": type(STORE).__name__}


# ------------------------------------------------------------------ Pagos
def _send_webhook(order: dict, event_suffix: str = "captured") -> bool:
    url, secret = os.environ.get("WEBHOOK_URL", ""), os.environ.get("WEBHOOK_HMAC_SECRET", "")
    if not url or not secret:
        log("webhook_not_configured", severity="WARNING")
        return False
    payload = {"providerEventId": f"az-{order['paymentOrderId']}-{event_suffix}",
               "paymentOrderId": order["paymentOrderId"], "paymentId": order["paymentId"],
               "status": order["status"], "amountCents": order["amountCents"], "currency": order["currency"],
               "occurredAt": now_iso(), "correlationId": order.get("correlationId"), "provider": "azure"}
    raw = json.dumps(payload, separators=(",", ":"))
    ts = str(int(time.time()))
    sig = hmac.new(secret.encode(), f"{ts}.{raw}".encode(), hashlib.sha256).hexdigest()
    req = urllib.request.Request(url, data=raw.encode(), method="POST", headers={  # noqa: S310
        "Content-Type": "application/json", "X-Nexo-Timestamp": ts, "X-Nexo-Signature": sig,
        "X-Correlation-Id": order.get("correlationId") or ""})
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:  # noqa: S310 - URL configurada por IaC
            ok = resp.status == 202
    except Exception as exc:  # noqa: BLE001
        log("webhook_delivery_failed", severity="WARNING", error=type(exc).__name__)
        ok = False
    STORE.insert(EVENTS, order["paymentOrderId"], f"{time.time_ns()}",
                 {"delivered": ok, "at": now_iso(), "providerEventId": payload["providerEventId"]})
    log("webhook_sent", delivered=ok, providerEventId=payload["providerEventId"])
    return ok


@app.post("/api/payment-orders")
def create_order():
    b = request.get_json(force=True) or {}
    oid, amount = str(b.get("paymentOrderId", ""))[:80], b.get("amountCents")
    if not oid or not isinstance(amount, int) or amount <= 0 or b.get("currency", "PEN") != "PEN":
        return err("BAD_REQUEST", "paymentOrderId, amountCents>0 y currency=PEN requeridos", 400)
    existing = STORE.get(ORDERS, run_id(), oid)
    if existing:
        if existing[0]["amountCents"] != amount:
            return err("CONFLICT", "paymentOrderId reutilizado con otro importe", 409)
        return existing[0], 200
    order = {"paymentOrderId": oid, "amountCents": amount, "currency": "PEN", "status": "CREATED",
             "payerRef": b.get("payerRef"), "requestId": b.get("requestId"), "correlationId": b.get("correlationId"),
             "captures": 0, "createdAt": now_iso(), "runId": run_id()}
    try:
        STORE.insert(ORDERS, run_id(), oid, order)
    except Conflict:
        return STORE.get(ORDERS, run_id(), oid)[0], 200
    log("order_created", paymentOrderId=oid, amountCents=amount)
    return order, 201


@app.post("/api/payment-orders/<oid>/capture")
def capture(oid: str):
    b = request.get_json(silent=True) or {}
    for _ in range(3):
        cur = STORE.get(ORDERS, run_id(), oid)
        if not cur:
            return err("NOT_FOUND", "Orden no existe", 404)
        order, etag = cur
        if order["status"] != "CREATED":
            log("capture_duplicate_ignored", paymentOrderId=oid, status=order["status"])
            return order, 200  # nunca un segundo cobro
        order.update(status="CAPTURED", captures=order["captures"] + 1, capturedAt=now_iso(),
                     paymentId="PAY-" + hashlib.sha256(oid.encode()).hexdigest()[:12].upper())
        try:
            STORE.update(ORDERS, run_id(), oid, order, etag)
            break
        except Conflict:
            continue
    else:
        return err("UNAVAILABLE", "Contención en la orden; reintente", 503)
    log("payment_captured", paymentOrderId=oid, amountCents=order["amountCents"])
    _send_webhook(order)
    if b.get("simulateDuplicateWebhook"):
        _send_webhook(order)  # AC03: entrega duplicada deliberada (mismo providerEventId)
    return order, 200


@app.get("/api/payment-orders/<oid>")
def get_order(oid: str):
    cur = STORE.get(ORDERS, run_id(), oid)
    return (cur[0], 200) if cur else err("NOT_FOUND", "Orden no existe", 404)


@app.post("/api/payment-orders/<oid>/redeliver")
def redeliver(oid: str):
    cur = STORE.get(ORDERS, run_id(), oid)
    if not cur or cur[0]["status"] != "CAPTURED":
        return err("CONFLICT", "Sólo órdenes capturadas", 409)
    return {"delivered": _send_webhook(cur[0])}, 200


@app.post("/api/refunds")
def refund():
    b = request.get_json(force=True) or {}
    oid, rid = b.get("paymentOrderId", ""), b.get("refundId", "")
    if not oid or not rid:
        return err("BAD_REQUEST", "paymentOrderId y refundId requeridos", 400)
    for _ in range(3):
        cur = STORE.get(ORDERS, run_id(), oid)
        if not cur:
            return err("NOT_FOUND", "Orden no existe", 404)
        order, etag = cur
        if order["status"] == "REFUNDED":
            return order, 200  # reversa idempotente
        if order["status"] != "CAPTURED":
            return err("CONFLICT", "Sólo se revierten órdenes capturadas", 409)
        order.update(status="REFUNDED", refundId=rid, refundedAt=now_iso(), refundReason=b.get("reason"))
        try:
            STORE.update(ORDERS, run_id(), oid, order, etag)
            break
        except Conflict:
            continue
    try:
        STORE.insert(REFUNDS, run_id(), rid, {"refundId": rid, "paymentOrderId": oid, "at": now_iso()})
    except Conflict:
        pass
    log("payment_refunded", paymentOrderId=oid, refundId=rid)
    return order, 200


@app.get("/api/admin/stats")
def stats():
    orders = STORE.query(ORDERS, run_id())
    return {"runId": run_id(), "orders": len(orders),
            "effectiveCaptures": sum(1 for o in orders if o.get("captures", 0) > 0),
            "captureAttemptsRecorded": sum(o.get("captures", 0) for o in orders),
            "refunds": sum(1 for o in orders if o["status"] == "REFUNDED")}


# ------------------------------------------------------------------ I-02 / I-03
def _iso_days_ago(days: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - days * 86400))


@app.get("/api/support/signals")
def support_signals():
    cursor = int(request.args.get("cursor") or 0)
    items = [{"source": "support", "sourceId": f"support-{s['seq']}", "externalId": s["externalId"],
              "signalType": s["signalType"], "value": s["value"], "sourceVersion": s["sourceVersion"],
              "observedAt": _iso_days_ago(s["observedDaysAgo"])} for s in FIX["supportSignals"] if s["seq"] > cursor]
    return {"items": items, "cursor": str(max([cursor] + [s["seq"] for s in FIX["supportSignals"]]))}


@app.get("/api/payments/signals")
def payment_signals():
    cursor = request.args.get("cursor") or "0"
    orders = sorted(STORE.query(ORDERS, run_id()), key=lambda o: o.get("capturedAt") or o["createdAt"])
    items = []
    for o in orders:
        stamp = o.get("refundedAt") or o.get("capturedAt") or o["createdAt"]
        if stamp <= cursor and cursor != "0":
            continue
        payer = FIX["payerMap"].get(o.get("payerRef"), o.get("payerRef"))
        items.append({"source": "payments", "sourceId": f"payments-{o['paymentOrderId']}-{o['status']}",
                      "externalId": payer, "signalType": "payment_status",
                      "value": {"status": o["status"], "amountCents": o["amountCents"]},
                      "sourceVersion": {"CREATED": 1, "CAPTURED": 2, "REFUNDED": 3}[o["status"]], "observedAt": stamp})
    last = max([cursor] + [i["observedAt"] for i in items])
    return {"items": items, "cursor": last}


@app.get("/api/support/evidence")
def support_evidence():
    sid, aid = request.args.get("studentId"), request.args.get("assessmentId")
    out = []
    for e in FIX["supportEvidence"]:
        if (sid and e["studentId"] != sid) or (aid and e["assessmentId"] != aid):
            continue
        content = e["content"].encode()
        out.append({k: e[k] for k in ("evidenceSourceId", "source", "kind", "studentId", "courseId",
                                      "assessmentId", "attemptId", "contentType")} |
                   {"sourceVersion": 1, "sizeBytes": len(content),
                    "expiresAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + e["expiresInHours"] * 3600)),
                    **({"sha256": hashlib.sha256(content).hexdigest()} if e.get("provideHash") else {})})
    return {"items": out}


@app.get("/api/support/evidence/<eid>/content")
def support_content(eid: str):
    e = next((x for x in FIX["supportEvidence"] if x["evidenceSourceId"] == eid), None)
    if not e:
        return err("NOT_FOUND", "Evidencia no existe", 404)
    return {"evidenceSourceId": eid, "contentType": e["contentType"],
            "contentBase64": base64.b64encode(e["content"].encode()).decode()}


if __name__ == "__main__":  # pragma: no cover
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "8000")))
