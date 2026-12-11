"""API Pagos (Adapter, PAT11): encapsula Azure Pagos Digitales (SUP-02).

Proveedor por configuración (``PAYMENTS_PROVIDER``):
- ``azure``: App Service en el Resource Group de Azure (``azure/payments_app``),
  autenticado con header ``X-Api-Key`` (clave generada por Terraform).
- ``aws-mock``: contingencia con el mismo contrato en ``/mock/payments`` (IAM).

Todas las operaciones son idempotentes por ``paymentOrderId``/``refundId``: un
reintento nunca genera un segundo cobro (SPEC §4 I-01 regla 3, AC03).
"""
from __future__ import annotations

from ..common import config, obs, timeline
from ..common.aws_http import signed_call
from ..common.http import BusinessError, TransientError, call

PROVIDER = config.env("PAYMENTS_PROVIDER", "azure")
AZURE_URL = config.env("AZURE_PAYMENTS_URL", "")
MOCKS = config.env("MOCKS_BASE_URL", "")


def _api_key() -> str:
    return config.secret_json("INTEGRATION_SECRET_ARN")["azurePaymentsApiKey"]


def _pay(method: str, path: str, body: dict | None, run_id: str | None):
    comp = "azure.payments" if PROVIDER == "azure" else "mock.payments"
    origin = "real" if PROVIDER == "azure" else "mock"
    with obs.Timer() as t:
        if PROVIDER == "azure":
            status, data = call(method, f"{AZURE_URL}/api/{path}", body,
                                {"X-Api-Key": _api_key(), "X-Run-Id": run_id or ""}, timeout=8)
        else:
            status, data = signed_call(method, f"{MOCKS}/mock/payments/{path}", body,
                                       extra_headers={"X-Run-Id": run_id} if run_id else None)
    timeline.record(comp, f"{method} /{path}", "SUCCESS" if status < 400 else "ERROR", origin=origin,
                    duration_ms=t.ms, error_code=None if status < 400 else str(status))
    if status >= 500 or status in (408, 429):
        raise TransientError(f"payments_{status}")
    if status >= 400:
        raise BusinessError((data or {}).get("code", f"PAYMENTS_{status}") if isinstance(data, dict)
                            else f"PAYMENTS_{status}", "Operación de pago rechazada")
    return data


def _dispatch(event, context):
    ctx = event.get("context") or {}
    obs.reset(ctx.get("correlationId"), ctx.get("traceparent"))
    obs.bind(component="aws.api-pagos")
    action, p = event["action"], event.get("payload") or {}
    run = p.get("runId")
    if action == "create_order":
        return _pay("POST", "payment-orders", {
            "paymentOrderId": p["paymentOrderId"], "amountCents": p["amountCents"], "currency": "PEN",
            "requestId": p["requestId"], "payerRef": p["studentId"], "callbackUrl": p.get("callbackUrl"),
            "correlationId": obs.context().get("correlationId")}, run)
    if action == "capture":
        return _pay("POST", f"payment-orders/{p['paymentOrderId']}/capture",
                    {"simulateDuplicateWebhook": bool(p.get("duplicateWebhook"))}, run)
    if action == "get_order":
        return _pay("GET", f"payment-orders/{p['paymentOrderId']}", None, run)
    if action == "refund":
        return _pay("POST", "refunds", {"paymentOrderId": p["paymentOrderId"], "refundId": p["refundId"],
                                        "amountCents": p["amountCents"], "reason": p.get("reason")}, run)
    raise ValueError(f"Acción no soportada: {action}")


def handler(event, context):
    """Errores de negocio viajan como dato (no FunctionError) para no reintentarlos."""
    try:
        return _dispatch(event, context)
    except BusinessError as err:
        return {"error": {"type": "BusinessError", "code": err.code, "message": str(err)}}
