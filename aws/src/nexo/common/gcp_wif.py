"""Workload Identity Federation AWS -> Google Cloud sin claves JSON (SPEC §9, PAT15).

Flujo (DS-03 / DS-06):
1. La Lambda firma (SigV4) una solicitud ``sts:GetCallerIdentity`` con sus
   credenciales temporales del rol de ejecución -> *subject token*.
2. Google STS (``sts.googleapis.com/v1/token``) intercambia el subject token por
   un *federated access token* del pool/provider configurado.
3. IAM Credentials impersona la cuenta de servicio dedicada:
   ``generateAccessToken`` (Pub/Sub) o ``generateIdToken`` (Cloud Run, audiencia
   = URL del servicio).

El provider en GCP restringe por ``attribute.aws_role`` (condición de atributo)
a los roles exactos de esta cuenta; ningún otro rol de la cuenta AWS puede usarlo.
Implementado sin dependencias externas para mantener el ZIP de Lambda pequeño.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import json
import os
import time
import urllib.parse

from . import obs
from .http import TransientError, call

_cache: dict[str, tuple[str, float]] = {}
GOOGLE_STS = "https://sts.googleapis.com/v1/token"
IAM_CREDENTIALS = "https://iamcredentials.googleapis.com/v1/projects/-/serviceAccounts/{sa}:{method}"


def _sign(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode(), hashlib.sha256).digest()


def aws_subject_token(audience: str, *, access_key: str, secret_key: str,
                      session_token: str | None, region: str = "us-east-1",
                      now: dt.datetime | None = None) -> str:
    """Construye el subject token ``aws4_request`` que espera Google STS."""
    now = now or dt.datetime.now(dt.timezone.utc)
    amz_date = now.strftime("%Y%m%dT%H%M%SZ")
    date_stamp = now.strftime("%Y%m%d")
    host = f"sts.{region}.amazonaws.com"
    query = "Action=GetCallerIdentity&Version=2011-06-15"
    hdrs = {"host": host, "x-amz-date": amz_date, "x-goog-cloud-target-resource": audience}
    if session_token:
        hdrs["x-amz-security-token"] = session_token
    signed_headers = ";".join(sorted(hdrs))
    canonical_headers = "".join(f"{k}:{hdrs[k]}\n" for k in sorted(hdrs))
    payload_hash = hashlib.sha256(b"").hexdigest()
    canonical_request = "\n".join(["POST", "/", query, canonical_headers, signed_headers, payload_hash])
    scope = f"{date_stamp}/{region}/sts/aws4_request"
    string_to_sign = "\n".join(["AWS4-HMAC-SHA256", amz_date, scope,
                                hashlib.sha256(canonical_request.encode()).hexdigest()])
    k = _sign(_sign(_sign(_sign(("AWS4" + secret_key).encode(), date_stamp), region), "sts"), "aws4_request")
    signature = hmac.new(k, string_to_sign.encode(), hashlib.sha256).hexdigest()
    authorization = (f"AWS4-HMAC-SHA256 Credential={access_key}/{scope}, "
                     f"SignedHeaders={signed_headers}, Signature={signature}")
    header_list = [{"key": "Authorization", "value": authorization}]
    header_list += [{"key": k, "value": hdrs[k]} for k in sorted(hdrs)]
    token = {"url": f"https://{host}?{query}", "method": "POST", "headers": header_list}
    return urllib.parse.quote(json.dumps(token, separators=(",", ":")))


def _lambda_credentials() -> tuple[str, str, str | None]:
    try:
        import boto3
        creds = boto3.Session().get_credentials().get_frozen_credentials()
        return creds.access_key, creds.secret_key, creds.token
    except Exception:  # noqa: BLE001
        return (os.environ["AWS_ACCESS_KEY_ID"], os.environ["AWS_SECRET_ACCESS_KEY"],
                os.environ.get("AWS_SESSION_TOKEN"))


def federated_token(audience: str) -> str:
    cached = _cache.get("fed:" + audience)
    if cached and cached[1] > time.time() + 60:
        return cached[0]
    ak, sk, st = _lambda_credentials()
    subject = aws_subject_token(audience, access_key=ak, secret_key=sk, session_token=st,
                                region=os.environ.get("AWS_REGION", "us-east-1"))
    status, body = call("POST", GOOGLE_STS, {
        "grantType": "urn:ietf:params:oauth:grant-type:token-exchange",
        "audience": audience,
        "scope": "https://www.googleapis.com/auth/cloud-platform",
        "requestedTokenType": "urn:ietf:params:oauth:token-type:access_token",
        "subjectTokenType": "urn:ietf:params:aws:token-type:aws4_request",
        "subjectToken": subject,
    }, timeout=6)
    if status != 200:
        obs.error("gcp_sts_exchange_failed", status=status, googleError=str(body)[:300])
        raise TransientError(f"google_sts_{status}")
    token = body["access_token"]
    _cache["fed:" + audience] = (token, time.time() + int(body.get("expires_in", 3600)))
    return token


def sa_access_token(audience: str, service_account: str) -> str:
    key = f"at:{service_account}"
    cached = _cache.get(key)
    if cached and cached[1] > time.time() + 60:
        return cached[0]
    fed = federated_token(audience)
    status, body = call("POST", IAM_CREDENTIALS.format(sa=service_account, method="generateAccessToken"),
                        {"scope": ["https://www.googleapis.com/auth/cloud-platform"], "lifetime": "900s"},
                        {"Authorization": f"Bearer {fed}"}, timeout=6)
    if status != 200:
        obs.error("gcp_impersonation_failed", status=status, googleError=str(body)[:300])
        raise TransientError(f"google_iamcredentials_{status}")
    _cache[key] = (body["accessToken"], time.time() + 840)
    return body["accessToken"]


def sa_id_token(audience: str, service_account: str, target_audience: str) -> str:
    key = f"id:{service_account}:{target_audience}"
    cached = _cache.get(key)
    if cached and cached[1] > time.time() + 60:
        return cached[0]
    fed = federated_token(audience)
    status, body = call("POST", IAM_CREDENTIALS.format(sa=service_account, method="generateIdToken"),
                        {"audience": target_audience, "includeEmail": True},
                        {"Authorization": f"Bearer {fed}"}, timeout=6)
    if status != 200:
        obs.error("gcp_id_token_failed", status=status, googleError=str(body)[:300])
        raise TransientError(f"google_idtoken_{status}")
    _cache[key] = (body["token"], time.time() + 3000)
    return body["token"]
