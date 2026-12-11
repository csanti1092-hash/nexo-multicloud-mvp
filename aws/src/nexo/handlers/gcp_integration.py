"""Integración GCP WIF (conectores 06/11; DS-06, DS-08).

Rutas de usuario autorizadas por el Lambda Authorizer que se delegan a Cloud Run
con IAM (sin ``allUsers``):

- Tutor:   ``/v1/students/{id}`` y ``/v1/students/{id}/interventions`` -> API Estudiante 360
- Auditor: ``/v1/evidence``, ``/v1/evidence/{id}/verify|download`` -> API Evidencias
- Admin:   ``/v1/demo/jobs/{job}`` -> ejecuta Cloud Run Jobs (lista cerrada)

El backend AWS valida JWT/rol y el **ámbito** (studentId en scope); luego
transmite el contexto delegado (actorId, rol, scope) sólo desde esta integración
de confianza. Cloud Run verifica IAM (ID token con audiencia = URL del servicio)
y además comprueba que el emisor sea la SA de integración.
"""
from __future__ import annotations

import json
import urllib.parse

from ..common import config, gcp_wif, obs, timeline
from ..common.http import ApiError, api_handler, body_json, call, headers, principal, respond

AUDIENCE = config.env("GCP_WIF_AUDIENCE", "")
INTEGRATION_SA = config.env("GCP_INTEGRATION_SA", "")
E360_URL = config.env("GCP_E360_URL", "")
EVIDENCE_URL = config.env("GCP_EVIDENCE_URL", "")
RISK_URL = config.env("GCP_RISK_URL", "")
PROJECT = config.env("GCP_PROJECT_ID", "")
REGION = config.env("GCP_REGION", "us-central1")
JOBS = {"ingest": config.env("GCP_JOB_INGEST", ""), "evidence": config.env("GCP_JOB_EVIDENCE", "")}


def _delegate(p: dict) -> str:
    return json.dumps({"actorId": p["sub"], "role": p["role"], "scope": p["scope"], "name": p.get("name"),
                       "correlationId": obs.context().get("correlationId")}, separators=(",", ":"))


def _cloud_run(base: str, method: str, path: str, p: dict, body: dict | None = None,
               component: str = "gcp.api-e360"):
    if not base:
        raise ApiError("UNAVAILABLE", "Integración GCP no configurada en este despliegue", True)
    token = gcp_wif.sa_id_token(AUDIENCE, INTEGRATION_SA, base)
    hdrs = {"Authorization": f"Bearer {token}", "X-Nexo-Delegated-Context": _delegate(p)}
    with obs.Timer() as t:
        status, data = call(method, base + path, body, hdrs, timeout=10)
    timeline.record("aws.gcp-integration", f"WIF ID token -> {component}", "SUCCESS" if status < 500 else "ERROR",
                    duration_ms=t.ms)
    timeline.record(component, f"{method} {path.split('?')[0]}", "SUCCESS" if status < 400 else "ERROR",
                    duration_ms=t.ms, source="provider-response", error_code=None if status < 400 else str(status))
    return status, data


def _in_scope(p: dict, student_id: str) -> None:
    if student_id not in p["scope"]:
        raise ApiError("FORBIDDEN", "Estudiante fuera del ámbito autorizado")


def _run_job(job: str) -> dict:
    name = JOBS.get(job)
    if job == "risk":
        token = gcp_wif.sa_id_token(AUDIENCE, INTEGRATION_SA, RISK_URL)
        status, data = call("POST", f"{RISK_URL}/evaluate-pending", {"trigger": "admin-demo"},
                            {"Authorization": f"Bearer {token}"}, timeout=20)
        timeline.record("gcp.risk-engine", "evaluate-pending", "SUCCESS" if status < 400 else "ERROR")
        return {"job": job, "status": status, "result": data}
    if not name:
        raise ApiError("BAD_REQUEST", "Job no permitido")
    token = gcp_wif.sa_access_token(AUDIENCE, INTEGRATION_SA)
    url = f"https://run.googleapis.com/v2/projects/{PROJECT}/locations/{REGION}/jobs/{name}:run"
    status, data = call("POST", url, {"overrides": {"containerOverrides": [{"env": [
        {"name": "CORRELATION_ID", "value": obs.context().get("correlationId", "")}]}]}},
        {"Authorization": f"Bearer {token}"}, timeout=10)
    comp = "gcp.job-ingest" if job == "ingest" else "gcp.job-evidence"
    timeline.record(comp, "jobs.run", "SUCCESS" if status < 400 else "ERROR",
                    error_code=None if status < 400 else str(status))
    if status >= 400:
        raise ApiError("UNAVAILABLE", f"No se pudo ejecutar el job ({status})", True)
    return {"job": job, "executionOperation": data.get("name"), "status": "STARTED"}


@api_handler
def handler(event, context):
    p = principal(event)
    method, resource = event["httpMethod"], event["resource"]
    path_params = event.get("pathParameters") or {}
    qs = event.get("queryStringParameters") or {}
    obs.bind(component="aws.gcp-integration")

    if resource.startswith("/v1/students/{id}"):
        sid = path_params["id"]
        _in_scope(p, sid)
        sub = resource.replace("/v1/students/{id}", "")
        body = body_json(event) if method == "POST" else None
        if body is not None:
            body["idempotencyKey"] = headers(event).get("idempotency-key")
        status, data = _cloud_run(E360_URL, method, f"/students/{urllib.parse.quote(sid)}{sub}", p, body)
        return respond(status, data)

    if resource == "/v1/evidence":
        sid = qs.get("studentId", "")
        _in_scope(p, sid)
        query = urllib.parse.urlencode({k: v for k, v in qs.items() if k in ("studentId", "courseId", "assessmentId")})
        status, data = _cloud_run(EVIDENCE_URL, "GET", f"/evidence?{query}", p, component="gcp.api-evidence")
        return respond(status, data)

    if resource.startswith("/v1/evidence/{id}"):
        if not p["scope"]:
            raise ApiError("FORBIDDEN", "Auditor sin ámbito asignado")
        eid = urllib.parse.quote(path_params["id"])
        if resource.endswith("/verify"):
            body = body_json(event)
            status, data = _cloud_run(EVIDENCE_URL, "POST", f"/evidence/{eid}/verify", p,
                                      {"mode": body.get("mode", "custody")}, component="gcp.api-evidence")
            return respond(status, data)
        status, data = _cloud_run(EVIDENCE_URL, "GET", f"/evidence/{eid}/download", p, component="gcp.api-evidence")
        return respond(status, data)

    if resource == "/v1/demo/jobs/{job}":
        if p["role"] != "Administrator":
            raise ApiError("FORBIDDEN", "Sólo Administrador")
        return respond(202, _run_job(path_params["job"]))

    raise ApiError("NOT_FOUND", "Ruta no existe")
