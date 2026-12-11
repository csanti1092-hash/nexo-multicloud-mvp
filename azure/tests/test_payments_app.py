"""Azure Pagos Digitales: un solo cobro por orden (AC03), reversa idempotente (AC06), auth."""
import hashlib
import hmac
import json
import sys
from pathlib import Path
from unittest import mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "payments_app"))


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setenv("PAYMENTS_API_KEY", "pay-key")
    monkeypatch.setenv("INTEGRATION_API_KEY", "int-key")
    monkeypatch.setenv("WEBHOOK_URL", "https://example.invalid/v1/webhooks/payments")
    monkeypatch.setenv("WEBHOOK_HMAC_SECRET", "hmac-secret")
    monkeypatch.delenv("TABLES_CONNECTION_STRING", raising=False)
    import importlib

    import app as appmod
    importlib.reload(appmod)
    return appmod.app.test_client(), appmod


H = {"X-Api-Key": "pay-key", "X-Run-Id": "T1"}


def test_auth(client):
    c, _ = client
    assert c.get("/api/payment-orders/x").status_code == 401
    assert c.get("/api/payment-orders/x", headers={"X-Api-Key": "int-key"}).status_code == 401  # sólo lectura señales
    assert c.get("/api/support/signals", headers={"X-Api-Key": "int-key"}).status_code == 200


def test_single_capture_and_signed_webhooks(client):
    c, appmod = client
    sent = []

    class Resp:
        status = 202
        def __enter__(self): return self
        def __exit__(self, *a): return False

    def fake_urlopen(req, timeout=0):
        sent.append(req)
        return Resp()

    with mock.patch.object(appmod.urllib.request, "urlopen", fake_urlopen):
        assert c.post("/api/payment-orders", json={"paymentOrderId": "PO-1", "amountCents": 60000}, headers=H).status_code == 201
        assert c.post("/api/payment-orders", json={"paymentOrderId": "PO-1", "amountCents": 60000}, headers=H).status_code == 200
        assert c.post("/api/payment-orders", json={"paymentOrderId": "PO-1", "amountCents": 1}, headers=H).status_code == 409
        r1 = c.post("/api/payment-orders/PO-1/capture", json={"simulateDuplicateWebhook": True}, headers=H).get_json()
        r2 = c.post("/api/payment-orders/PO-1/capture", json={}, headers=H).get_json()
    assert r1["status"] == r2["status"] == "CAPTURED" and r2["captures"] == 1
    assert len(sent) == 2  # webhook duplicado deliberado, mismo providerEventId
    bodies = [json.loads(r.data) for r in sent]
    assert bodies[0]["providerEventId"] == bodies[1]["providerEventId"]
    ts = sent[0].headers["X-nexo-timestamp"]
    expected = hmac.new(b"hmac-secret", f"{ts}.{sent[0].data.decode()}".encode(), hashlib.sha256).hexdigest()
    assert sent[0].headers["X-nexo-signature"] == expected
    assert c.get("/api/admin/stats", headers=H).get_json()["effectiveCaptures"] == 1


def test_refund_idempotent(client):
    c, appmod = client
    with mock.patch.object(appmod, "_send_webhook", return_value=True):
        c.post("/api/payment-orders", json={"paymentOrderId": "PO-2", "amountCents": 100}, headers=H)
        assert c.post("/api/refunds", json={"paymentOrderId": "PO-2", "refundId": "RF-2"}, headers=H).status_code == 409
        c.post("/api/payment-orders/PO-2/capture", json={}, headers=H)
        a = c.post("/api/refunds", json={"paymentOrderId": "PO-2", "refundId": "RF-2"}, headers=H).get_json()
        b = c.post("/api/refunds", json={"paymentOrderId": "PO-2", "refundId": "RF-2"}, headers=H).get_json()
    assert a["status"] == b["status"] == "REFUNDED"
