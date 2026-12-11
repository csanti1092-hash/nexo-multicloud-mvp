"""Proveedor de identidad de prueba (AUTH_MODE=mock, SPEC §9 contingencia).

- Login con cuentas ficticias predefinidas (``fixtures/seed.json``) y contraseña
  de demo generada por Terraform (``random_password``) guardada en Secrets Manager.
- Emite access tokens RS256 con exp corta (10 min), issuer/audience propios.
- **No** emite tokens arbitrarios por rol solicitado: el rol sale de la cuenta.
- JWKS público en ``/.well-known/jwks.json``.

Se indica en la UI y en la evidencia que NO es Microsoft Entra ID.
"""
from __future__ import annotations

import hmac
import json
import secrets
import time

from ..common import config, jwt_rs256, obs
from ..common.http import ApiError, api_handler, body_json, respond
from .mocks import seed

TOKEN_TTL_S = config.env_int("TOKEN_TTL_SECONDS", 600)
_failed: dict[str, list[float]] = {}


def _keys() -> tuple[jwt_rs256.RsaPrivateKey, dict]:
    s = config.secret_json("IDP_SECRET_ARN")
    key = jwt_rs256.RsaPrivateKey.from_pem(s["privateKeyPem"])
    return key, s


def jwks() -> dict:
    key, _ = _keys()
    return {"keys": [key.public.to_jwk()]}


def _throttle(username: str) -> None:
    now = time.time()
    attempts = [t for t in _failed.get(username, []) if now - t < 300]
    _failed[username] = attempts
    if len(attempts) >= 5:
        raise ApiError("RATE_LIMITED", "Demasiados intentos; espere unos minutos", True)


def issue(user: dict, key: jwt_rs256.RsaPrivateKey) -> str:
    now = int(time.time())
    claims = {
        "iss": config.env("IDP_ISSUER"), "aud": config.env("IDP_AUDIENCE"),
        "sub": f"mock|{user['username']}", "iat": now, "nbf": now, "exp": now + TOKEN_TTL_S,
        "jti": secrets.token_hex(8), "name": user["displayName"], "roles": [user["role"]],
        "auth_mode": "mock",
    }
    if user.get("studentId"):
        claims["student_id"] = user["studentId"]
    if user.get("scope") is not None:
        claims["scope_students"] = user["scope"]
    if user.get("tutorId"):
        claims["tutor_id"] = user["tutorId"]
    return jwt_rs256.sign(claims, key)


@api_handler
def handler(event, context):
    resource = event.get("resource", "")
    if resource.endswith("jwks.json"):
        return respond(200, jwks(), {"Cache-Control": "public, max-age=300"})
    if resource.endswith("openid-configuration"):
        issuer = config.env("IDP_ISSUER")
        return respond(200, {"issuer": issuer, "jwks_uri": f"{issuer}/.well-known/jwks.json",
                             "id_token_signing_alg_values_supported": ["RS256"],
                             "x-nexo-auth-mode": "mock (no es Microsoft Entra ID)"})
    if resource.endswith("/auth/login") and event["httpMethod"] == "POST":
        body = body_json(event)
        username = str(body.get("username", "")).strip().lower()[:64]
        password = str(body.get("password", ""))
        _throttle(username)
        key, secret = _keys()
        user = next((u for u in seed()["users"] if u["username"] == username), None)
        if not user or not hmac.compare_digest(password.encode(), secret["demoPassword"].encode()):
            _failed.setdefault(username, []).append(time.time())
            obs.warn("login_failed", username=username if user else "unknown")
            raise ApiError("UNAUTHENTICATED", "Credenciales inválidas")
        token = issue(user, key)
        obs.info("login_ok", role=user["role"])
        obs.metric("logins", outcome="ok", role=user["role"])
        return respond(200, {"access_token": token, "token_type": "Bearer", "expires_in": TOKEN_TTL_S,
                             "auth_mode": "mock", "user": {k: user.get(k) for k in
                                                           ("username", "displayName", "role", "studentId", "scope")}})
    if resource.endswith("/auth/accounts") and event["httpMethod"] == "GET":
        # Lista de cuentas de demo (sin contraseñas) para la pantalla de login
        return respond(200, {"accounts": [{k: u.get(k) for k in ("username", "displayName", "role")}
                                          for u in seed()["users"]], "auth_mode": "mock"})
    raise ApiError("NOT_FOUND", "Ruta no existe")


def _debug():  # pragma: no cover
    print(json.dumps(jwks()))
