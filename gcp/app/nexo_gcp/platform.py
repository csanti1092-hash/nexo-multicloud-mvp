"""Adaptadores de plataforma GCP + federación GCP -> AWS (sin claves).

- Firestore (base de datos nombrada), Cloud Storage, Pub/Sub (REST con ADC).
- ID tokens servicio a servicio vía metadata server (``fetch_id_token``).
- Verificación del llamador: Cloud Run ya validó el ID token (IAM invoker); aquí
  se comprueba además el ``email`` emisor contra la lista permitida
  (defensa en profundidad, SPEC §5 "no confiar en headers del navegador").
- Federación inversa para los Jobs: ID token de Google (audiencia configurada)
  -> ``sts:AssumeRoleWithWebIdentity`` -> SigV4 hacia ``/mock/*`` (API IAM de AWS).
"""
from __future__ import annotations

import base64
import json
import os
from functools import lru_cache

import requests

from . import obs

PROJECT = os.environ.get("GCP_PROJECT_ID", "")
DATABASE = os.environ.get("FIRESTORE_DATABASE", "(default)")


class Forbidden(Exception):
    pass


@lru_cache(maxsize=1)
def db():
    from google.cloud import firestore
    return firestore.Client(project=PROJECT or None, database=DATABASE)


@lru_cache(maxsize=1)
def gcs():
    from google.cloud import storage
    return storage.Client(project=PROJECT or None)


@lru_cache(maxsize=1)
def _session():
    import google.auth
    from google.auth.transport.requests import AuthorizedSession
    creds, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
    return AuthorizedSession(creds)


def publish(topic: str, envelope: dict) -> str:
    msg = {"data": base64.b64encode(json.dumps(envelope).encode()).decode(),
           "attributes": {"eventType": envelope["eventType"], "eventId": envelope["eventId"],
                          "correlationId": envelope.get("correlationId") or "", "traceparent": obs.traceparent(),
                          "origin": "gcp"}}
    resp = _session().post(f"https://pubsub.googleapis.com/v1/projects/{PROJECT}/topics/{topic}:publish",
                           json={"messages": [msg]}, timeout=10)
    resp.raise_for_status()
    return resp.json()["messageIds"][0]


def id_token(audience: str) -> str:
    import google.auth.transport.requests
    from google.oauth2 import id_token as gid
    return gid.fetch_id_token(google.auth.transport.requests.Request(), audience)


def call_service(url: str, path: str, body: dict | None = None, method: str = "POST", timeout: int = 15):
    hdrs = {"Authorization": f"Bearer {id_token(url)}", "traceparent": obs.traceparent(),
            "X-Correlation-Id": obs.context().get("correlationId") or ""}
    return requests.request(method, url + path, json=body, headers=hdrs, timeout=timeout)


def _jwt_payload(token: str) -> dict:
    try:
        part = token.split(".")[1]
        return json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
    except Exception:  # noqa: BLE001
        return {}


def caller_email(headers) -> str | None:
    """Email del ID token ya verificado por Cloud Run (header Authorization)."""
    auth = headers.get("Authorization", "")
    if not auth.lower().startswith("bearer "):
        return None
    return _jwt_payload(auth[7:]).get("email")


def require_caller(headers, allowed_env: str) -> str:
    allowed = {e.strip() for e in os.environ.get(allowed_env, "").split(",") if e.strip()}
    email = caller_email(headers)
    if os.environ.get("ALLOW_ANY_CALLER") == "true":  # sólo pruebas locales
        return email or "local"
    if not email or email not in allowed:
        obs.log("WARNING", "caller_rejected", caller=email or "none")
        raise Forbidden("caller_not_allowed")
    return email


def delegated_context(headers) -> dict:
    """Contexto del usuario transmitido por la Integración GCP de AWS (actor, rol, ámbito)."""
    raw = headers.get("X-Nexo-Delegated-Context")
    if not raw:
        raise Forbidden("missing_delegated_context")
    ctx = json.loads(raw)
    if not ctx.get("actorId") or not ctx.get("role"):
        raise Forbidden("invalid_delegated_context")
    return ctx


# ------------------------------------------------------------- GCP -> AWS (federación)
_aws_creds: dict = {}


def _aws_credentials():
    import time

    import boto3
    if _aws_creds.get("exp", 0) > time.time() + 120:
        return _aws_creds["creds"]
    token = id_token(os.environ["AWS_FEDERATION_AUDIENCE"])
    resp = boto3.client("sts", region_name=os.environ.get("AWS_REGION", "us-east-1")).assume_role_with_web_identity(
        RoleArn=os.environ["AWS_MOCKS_ROLE_ARN"], RoleSessionName=f"gcp-{os.environ.get('SERVICE', 'job')}",
        WebIdentityToken=token, DurationSeconds=3600)
    c = resp["Credentials"]
    _aws_creds.update(creds=c, exp=c["Expiration"].timestamp())
    return c


def aws_mock(method: str, path: str, params: dict | None = None):
    """GET firmado SigV4 hacia API Gateway (/mock/*) con credenciales federadas temporales."""
    from botocore.auth import SigV4Auth
    from botocore.awsrequest import AWSRequest
    from botocore.credentials import Credentials

    c = _aws_credentials()
    url = os.environ["AWS_MOCKS_BASE_URL"].rstrip("/") + "/mock/" + path.lstrip("/")
    if params:
        url += "?" + "&".join(f"{k}={requests.utils.quote(str(v))}" for k, v in params.items())
    req = AWSRequest(method=method, url=url, headers={"X-Correlation-Id": obs.context().get("correlationId") or ""})
    SigV4Auth(Credentials(c["AccessKeyId"], c["SecretAccessKey"], c["SessionToken"]), "execute-api",
              os.environ.get("AWS_REGION", "us-east-1")).add_auth(req)
    resp = requests.request(method, url, headers=dict(req.headers), timeout=15)
    resp.raise_for_status()
    return resp.json()


def azure_api(path: str, params: dict | None = None):
    """Atención y Reclamos / Pagos Digitales en Azure (API key de integración)."""
    base = os.environ.get("AZURE_APP_URL", "")
    if not base:
        raise RuntimeError("azure_not_configured")
    resp = requests.get(base.rstrip("/") + "/api/" + path.lstrip("/"), params=params,
                        headers={"X-Api-Key": os.environ.get("AZURE_INTEGRATION_KEY", ""),
                                 "X-Correlation-Id": obs.context().get("correlationId") or ""}, timeout=15)
    resp.raise_for_status()
    return resp.json()
