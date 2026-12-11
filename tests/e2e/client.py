"""Cliente HTTP mínimo (stdlib) para smoke/acceptance contra el despliegue real.

Configuración (en orden): variables NEXO_API_BASE / NEXO_DEMO_PASSWORD, o outputs
de Terraform (``portal_url``) y Secrets Manager (``demo_password_command``).
"""
from __future__ import annotations

import json
import os
import subprocess
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TF = os.environ.get("TF_BIN") or (
    "terraform" if subprocess.call(["which", "terraform"], stdout=subprocess.DEVNULL) == 0 else "tofu")


def tf_output(stack: str, name: str) -> str:
    try:
        return subprocess.check_output([TF, "output", "-raw", name], cwd=ROOT / "infra" / "stacks" / stack,
                                       stderr=subprocess.DEVNULL, text=True).strip()
    except Exception:  # noqa: BLE001
        return ""


def base_url() -> str:
    return (os.environ.get("NEXO_API_BASE") or tf_output("aws", "portal_url")).rstrip("/")


def demo_password() -> str:
    if os.environ.get("NEXO_DEMO_PASSWORD"):
        return os.environ["NEXO_DEMO_PASSWORD"]
    cmd = tf_output("aws", "demo_password_command")
    return subprocess.check_output(cmd, shell=True, text=True).strip()  # noqa: S602 - comando de output propio


class HttpError(Exception):
    def __init__(self, status, body):
        super().__init__(f"HTTP {status}: {body}")
        self.status, self.body = status, body


class Client:
    def __init__(self, base: str | None = None):
        self.base = base or base_url()
        self.token = None
        self.user = None

    def login(self, username: str, password: str | None = None) -> Client:
        data = self.call("POST", "/v1/auth/login", {"username": username, "password": password or demo_password()},
                         auth=False)
        self.token, self.user = data["access_token"], data["user"]
        return self

    def call(self, method: str, path: str, body=None, *, auth=True, idem: str | None = None,
             cid: str | None = None, token: str | None = None, expect: tuple = ()):
        hdrs = {"Content-Type": "application/json"}
        tok = token if token is not None else (self.token if auth else None)
        if tok:
            hdrs["Authorization"] = f"Bearer {tok}"
        if idem:
            hdrs["Idempotency-Key"] = idem
        if cid:
            hdrs["X-Correlation-Id"] = cid
        req = urllib.request.Request(self.base + path, method=method, headers=hdrs,
                                     data=None if body is None else json.dumps(body).encode())
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310
                status, raw = resp.status, resp.read().decode()
        except urllib.error.HTTPError as exc:
            status, raw = exc.code, exc.read().decode()
        try:
            data = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            data = {"raw": raw}
        if status >= 400 and status not in expect:
            raise HttpError(status, data)
        return (status, data) if expect else data

    # ------------------------------------------------------------ helpers de matrícula
    def enroll(self, section_ids: list[str], term: str = "2027-I") -> dict:
        return self.call("POST", "/v1/enrollments", {"term": term, "sectionIds": section_ids},
                         idem=str(uuid.uuid4()), cid="COR-E2E-" + uuid.uuid4().hex[:6].upper())

    def wait_status(self, request_id: str, targets: set[str], timeout: int = 120, seen: set | None = None) -> dict:
        end = time.time() + timeout
        while time.time() < end:
            r = self.call("GET", f"/v1/enrollments/{request_id}")
            if seen is not None:
                seen.add(r["status"])
            if r["status"] in targets:
                return r
            time.sleep(2)
        raise TimeoutError(f"{request_id} no llegó a {targets} (último: {r['status']})")

    def pay(self, req: dict, key: str | None = None) -> dict:
        return self.call("POST", f"/v1/enrollments/{req['requestId']}/pay", {"paymentOrderId": req["orderId"]},
                         idem=key or str(uuid.uuid4()))
