"""AC20 (JWT), regla 7 (HMAC webhook) y PAT15 (subject token WIF)."""
import json
import time
import urllib.parse

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from nexo.common import gcp_wif, jwt_rs256
from nexo.handlers import webhook


@pytest.fixture(scope="module")
def key():
    k = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL,
                          serialization.NoEncryption()).decode()
    return k, jwt_rs256.RsaPrivateKey.from_pem(pem)


def _claims(**over):
    now = int(time.time())
    c = {"iss": "https://idp.test", "aud": "nexo-api", "sub": "mock|ana", "exp": now + 600, "nbf": now,
         "roles": ["Student"]}
    c.update(over)
    return c


def test_roundtrip_and_interop(key):
    crypto_key, ours = key
    token = jwt_rs256.sign(_claims(), ours)
    jwks = {"keys": [ours.public.to_jwk()]}
    assert jwt_rs256.verify(token, jwks, issuer="https://idp.test", audience="nexo-api")["sub"] == "mock|ana"
    # Interoperabilidad: la firma es PKCS#1 v1.5 estándar verificable por cryptography
    h, p, s = token.split(".")
    crypto_key.public_key().verify(jwt_rs256.b64url_decode(s), f"{h}.{p}".encode(), padding.PKCS1v15(),
                                   hashes.SHA256())


def test_pkcs8_pem_supported(key):
    crypto_key, ours = key
    pem8 = crypto_key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                    serialization.NoEncryption()).decode()
    assert jwt_rs256.RsaPrivateKey.from_pem(pem8) == ours


@pytest.mark.parametrize("over,reason", [
    ({"exp": int(time.time()) - 3600}, "expired"),
    ({"aud": "otra-api"}, "bad_audience"),
    ({"iss": "https://evil"}, "bad_issuer"),
    ({"nbf": int(time.time()) + 3600}, "not_yet_valid"),
])
def test_rejections(key, over, reason):
    _, ours = key
    token = jwt_rs256.sign(_claims(**over), ours)
    with pytest.raises(jwt_rs256.JwtError) as exc:
        jwt_rs256.verify(token, {"keys": [ours.public.to_jwk()]}, issuer="https://idp.test", audience="nexo-api")
    assert exc.value.reason == reason


def test_tampered_and_alg_none(key):
    _, ours = key
    token = jwt_rs256.sign(_claims(), ours)
    h, p, s = token.split(".")
    forged = jwt_rs256.b64url_encode(json.dumps(_claims(roles=["Administrator"])).encode())
    jwks = {"keys": [ours.public.to_jwk()]}
    with pytest.raises(jwt_rs256.JwtError, match="bad_signature"):
        jwt_rs256.verify(f"{h}.{forged}.{s}", jwks, issuer="https://idp.test", audience="nexo-api")
    none_hdr = jwt_rs256.b64url_encode(b'{"alg":"none","kid":"x"}')
    with pytest.raises(jwt_rs256.JwtError, match="alg_not_allowed"):
        jwt_rs256.verify(f"{none_hdr}.{p}.", jwks, issuer="https://idp.test", audience="nexo-api")


def test_webhook_hmac_window():
    raw = '{"providerEventId":"e1"}'
    now = int(time.time())
    sig = webhook.signature("s3cr3t", str(now), raw)
    webhook.verify("s3cr3t", str(now), sig, raw, now=now)
    from nexo.common.http import ApiError
    with pytest.raises(ApiError):
        webhook.verify("s3cr3t", str(now - 301), webhook.signature("s3cr3t", str(now - 301), raw), raw, now=now)
    with pytest.raises(ApiError):
        webhook.verify("s3cr3t", str(now), sig, raw.replace("e1", "e2"), now=now)
    with pytest.raises(ApiError):
        webhook.verify("otro", str(now), sig, raw, now=now)


def test_wif_subject_token_matches_botocore_sigv4():
    import datetime as dt
    from unittest import mock

    from botocore.auth import SigV4Auth
    from botocore.awsrequest import AWSRequest
    from botocore.credentials import Credentials

    aud = "//iam.googleapis.com/projects/123/locations/global/workloadIdentityPools/p/providers/aws"
    fixed = dt.datetime(2026, 12, 11, 20, 0, 0, tzinfo=dt.timezone.utc)
    token = gcp_wif.aws_subject_token(aud, access_key="AKIDEXAMPLE", secret_key="secret", session_token="tok",
                                      region="us-east-1", now=fixed)
    decoded = json.loads(urllib.parse.unquote(token))
    assert decoded["method"] == "POST"
    assert decoded["url"] == "https://sts.us-east-1.amazonaws.com?Action=GetCallerIdentity&Version=2011-06-15"
    hdrs = {h["key"]: h["value"] for h in decoded["headers"]}
    assert hdrs["x-goog-cloud-target-resource"] == aud
    # Comparación cruzada con botocore (misma fecha)
    req = AWSRequest(method="POST", url=decoded["url"], headers={"x-goog-cloud-target-resource": aud})
    with mock.patch("botocore.auth.get_current_datetime", return_value=fixed.replace(tzinfo=None)):
        SigV4Auth(Credentials("AKIDEXAMPLE", "secret", "tok"), "sts", "us-east-1").add_auth(req)
    assert req.headers["X-Amz-Date"] == hdrs["x-amz-date"]
    assert req.headers["Authorization"].split("Signature=")[1] == hdrs["Authorization"].split("Signature=")[1]


def test_spki_public_key_matches_private(key):
    crypto_key, ours = key
    spki = crypto_key.public_key().public_bytes(serialization.Encoding.PEM,
                                                serialization.PublicFormat.SubjectPublicKeyInfo).decode()
    assert jwt_rs256.RsaPublicKey.from_pem(spki) == ours.public


def test_authorizer_allows_and_denies(key, monkeypatch):
    import importlib

    crypto_key, ours = key
    spki = crypto_key.public_key().public_bytes(serialization.Encoding.PEM,
                                                serialization.PublicFormat.SubjectPublicKeyInfo).decode()
    monkeypatch.setenv("JWT_PUBLIC_KEY_PEM", spki)
    monkeypatch.setenv("JWT_ISSUER", "https://idp.test")
    monkeypatch.setenv("JWT_AUDIENCE", "nexo-api")
    from nexo.handlers import authorizer
    importlib.reload(authorizer)
    arn = "arn:aws:execute-api:us-east-1:123:abc/demo/GET/v1/offer"
    tok = jwt_rs256.sign(_claims(student_id="NX-001"), ours)
    ok = authorizer.handler({"headers": {"Authorization": f"Bearer {tok}"}, "httpMethod": "GET",
                             "resource": "/v1/offer", "methodArn": arn}, None)
    assert ok["policyDocument"]["Statement"][0]["Effect"] == "Allow" and ok["context"]["studentId"] == "NX-001"
    deny = authorizer.handler({"headers": {"Authorization": f"Bearer {tok}"}, "httpMethod": "GET",
                               "resource": "/v1/finops", "methodArn": arn}, None)
    assert deny["policyDocument"]["Statement"][0]["Effect"] == "Deny"   # rol no permitido -> 403
    with pytest.raises(Exception, match="Unauthorized"):
        authorizer.handler({"headers": {}, "httpMethod": "GET", "resource": "/v1/offer", "methodArn": arn}, None)
