"""Llamadas HTTP firmadas con SigV4 (execute-api) y API Académica/Pagos vía Lambda Invoke.

Rutas de integración internas usan IAM (SPEC §3 capa 2: "integración interna usa
IAM SigV4"); nunca un endpoint mock público sin control.
"""
from __future__ import annotations

import json
import os
from functools import lru_cache

from . import obs
from .http import BusinessError, TransientError, call


def signed_call(method: str, url: str, body: dict | None = None, timeout: float = 4.0,
                extra_headers: dict | None = None):
    import boto3
    from botocore.auth import SigV4Auth
    from botocore.awsrequest import AWSRequest

    data = None if body is None else json.dumps(body)
    hdrs = {"Content-Type": "application/json", **(extra_headers or {})}
    req = AWSRequest(method=method, url=url, data=data, headers=hdrs)
    creds = boto3.Session().get_credentials().get_frozen_credentials()
    SigV4Auth(creds, "execute-api", os.environ.get("AWS_REGION", "us-east-1")).add_auth(req)
    signed = {k: v for k, v in req.headers.items()}
    return call(method, url, body, signed, timeout=timeout)


@lru_cache(maxsize=1)
def _lambda():
    import boto3
    from botocore.config import Config
    return boto3.client("lambda", config=Config(read_timeout=15, retries={"max_attempts": 0}))


def invoke(function_name_env: str, action: str, payload: dict) -> dict:
    """Invoca API Académica / API Pagos (Lambda) con IAM y propaga contexto."""
    msg = {"action": action, "payload": payload, "context": {
        "correlationId": obs.context().get("correlationId"), "traceparent": obs.traceparent()}}
    resp = _lambda().invoke(FunctionName=os.environ[function_name_env], Payload=json.dumps(msg).encode())
    body = json.loads(resp["Payload"].read() or b"{}")
    if resp.get("FunctionError"):
        obs.error("adapter_function_error", function=function_name_env, action=action)
        raise TransientError(f"{function_name_env}:{action}")
    if isinstance(body, dict) and isinstance(body.get("error"), dict) and body["error"].get("type") == "BusinessError":
        raise BusinessError(body["error"].get("code", "BUSINESS"), body["error"].get("message", ""))
    return body
