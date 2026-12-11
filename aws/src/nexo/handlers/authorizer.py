"""Lambda Authorizer (REQUEST) para rutas de usuario (SPEC §9, AC20).

Valida issuer, audiencia, firma RS256, exp/nbf y rol permitido para el método y
recurso. Acepta **un único issuer configurado** (mock o Entra), nunca ambos.
Devuelve contexto (sub, role, studentId, scope) que los backends usan para
autorización por recurso; jamás se confía en studentId del payload.

401 -> "Unauthorized" (token ausente/inválido). 403 -> política Deny (rol no
permitido para la ruta).
"""
from __future__ import annotations

from functools import lru_cache

from ..common import config, jwt_rs256, obs

ISSUER = config.env("JWT_ISSUER", "")
AUDIENCE = config.env("JWT_AUDIENCE", "")

# Rutas -> roles permitidos (método + resource de API Gateway)
ROUTE_ROLES = {
    ("GET", "/v1/offer"): {"Student", "HelpDesk", "Administrator"},
    ("POST", "/v1/enrollments"): {"Student"},
    ("GET", "/v1/enrollments"): {"Student", "HelpDesk", "Administrator"},
    ("GET", "/v1/enrollments/{id}"): {"Student", "HelpDesk", "Administrator"},
    ("POST", "/v1/enrollments/{id}/pay"): {"Student"},
    ("GET", "/v1/me/schedule"): {"Student"},
    ("GET", "/v1/students/{id}"): {"Tutor"},
    ("GET", "/v1/students/{id}/interventions"): {"Tutor"},
    ("POST", "/v1/students/{id}/interventions"): {"Tutor"},
    ("GET", "/v1/evidence"): {"Auditor"},
    ("POST", "/v1/evidence/{id}/verify"): {"Auditor"},
    ("GET", "/v1/evidence/{id}/download"): {"Auditor"},
    ("GET", "/v1/operations/{correlationId}"): {"Administrator", "HelpDesk"},
    ("GET", "/v1/operations"): {"Administrator"},
    ("GET", "/v1/operations/summary"): {"Administrator"},
    ("GET", "/v1/finops"): {"Administrator"},
    ("POST", "/v1/demo/scenarios"): {"Administrator"},
    ("POST", "/v1/demo/jobs/{job}"): {"Administrator"},
    ("POST", "/v1/demo/reset"): {"Administrator"},
    ("GET", "/v1/demo/state"): {"Administrator"},
    ("POST", "/v1/demo/outbox/replay"): {"Administrator"},
}


@lru_cache(maxsize=1)
def _jwks() -> dict:
    """Clave pública (no secreta) inyectada por Terraform: sin red ni acceso a la clave privada.

    En AUTH_MODE=entra se reemplaza por el JWKS del tenant (JWKS_JSON) con rotación vía redeploy.
    """
    if config.env("JWKS_JSON", ""):
        import json
        return json.loads(config.env("JWKS_JSON"))
    return {"keys": [jwt_rs256.RsaPublicKey.from_pem(config.env("JWT_PUBLIC_KEY_PEM")).to_jwk()]}


def _policy(effect: str, method_arn: str, principal: str, ctx: dict | None = None) -> dict:
    # Recurso comodín de la etapa: el caché del authorizer no bloquea otras rutas;
    # la decisión por ruta se repite en cada invocación (caché TTL 0).
    arn_parts = method_arn.split("/")
    resource = "/".join(arn_parts[:2]) + "/*"
    out = {"principalId": principal, "policyDocument": {"Version": "2012-10-17", "Statement": [
        {"Action": "execute-api:Invoke", "Effect": effect, "Resource": resource}]}}
    if ctx:
        out["context"] = ctx
    return out


def handler(event, context):
    obs.reset(None)
    headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
    auth = headers.get("authorization", "")
    if not auth.lower().startswith("bearer "):
        raise Exception("Unauthorized")  # API Gateway -> 401
    try:
        claims = jwt_rs256.verify(auth[7:].strip(), _jwks(), issuer=ISSUER, audience=AUDIENCE)
    except jwt_rs256.JwtError as err:
        obs.warn("jwt_rejected", reason=err.reason)
        obs.metric("auth_rejected", outcome=err.reason)
        raise Exception("Unauthorized") from err
    roles = claims.get("roles") or []
    role = roles[0] if roles else None
    route = (event.get("httpMethod"), event.get("resource"))
    allowed = ROUTE_ROLES.get(route, set())
    if role not in allowed:
        obs.warn("role_forbidden", role=role, route=f"{route[0]} {route[1]}")
        obs.metric("auth_forbidden", outcome="forbidden")
        return _policy("Deny", event["methodArn"], claims["sub"])
    ctx = {"sub": claims["sub"], "role": role, "name": claims.get("name", ""),
           "studentId": claims.get("student_id", ""),
           "scope": ",".join(claims.get("scope_students", [])),
           "tutorId": claims.get("tutor_id", ""), "authMode": claims.get("auth_mode", "entra")}
    return _policy("Allow", event["methodArn"], claims["sub"], ctx)
