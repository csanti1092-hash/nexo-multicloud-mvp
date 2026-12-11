"""Cloud Run Services: API Estudiante 360, Identidad y Calidad, Motor de Riesgo,
API Evidencias y Validación y Custodia (SPEC §3 capa 3 GCP; DS-03..DS-06).

Todos se despliegan con ingress autenticado (IAM, sin ``allUsers``). Las rutas de
usuario llegan desde la Integración GCP de AWS con contexto delegado.
"""
from __future__ import annotations

import base64
import datetime as dt
import os
import secrets

from flask import Flask, jsonify, request

from . import domain, obs, platform

SERVICE = os.environ.get("SERVICE", "api-e360")
COMPONENT = {"api-e360": "gcp.api-e360", "identity-quality": "gcp.identity-quality",
             "risk-engine": "gcp.risk-engine", "api-evidence": "gcp.api-evidence",
             "custody": "gcp.custody"}[SERVICE]
TEMP_BUCKET = os.environ.get("TEMP_BUCKET", "")
CUSTODY_BUCKET = os.environ.get("CUSTODY_BUCKET", "")
RISK_URL = os.environ.get("RISK_URL", "")

app = Flask(__name__)
obs.init_tracing()


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat().replace("+00:00", "Z")


def err(code: str, message: str, status: int):
    return jsonify({"code": code, "message": message, "correlationId": obs.context().get("correlationId"),
                    "retryable": status >= 500}), status


@app.before_request
def _ctx():
    obs.reset(request.headers.get("X-Correlation-Id"), request.headers.get("traceparent"),
              request.headers.get("X-Cloud-Trace-Context"))
    obs.bind(componentId=COMPONENT)


@app.errorhandler(platform.Forbidden)
def _forbidden(exc):
    return err("FORBIDDEN", "Llamador o contexto no autorizado", 403)


@app.errorhandler(Exception)
def _unhandled(exc):
    obs.log("ERROR", "unhandled_error", errorType=type(exc).__name__, error=str(exc)[:200])
    return err("INTERNAL", "Error interno", 500)


@app.get("/healthz")
def health():
    return {"status": "ok", "service": SERVICE}


def _audit(tx, actor: str, action: str, target: str, result: str) -> None:
    ref = platform.db().collection("audit").document("AUD-" + secrets.token_hex(6))
    tx.set(ref, {"actorId": actor, "action": action, "targetId": target, "result": result, "timestamp": _now(),
                 "correlationId": obs.context().get("correlationId")})


# =================================================================== Identidad y Calidad
def process_signal(sig: dict, event_id: str, correlation_id: str | None) -> dict:
    """Transacción: dedupe + resolución de identidad + versión por fuente + perfil."""
    from google.cloud import firestore
    db = platform.db()
    processed_ref = db.collection("processedEvents").document(f"identity#{event_id}")
    # Eventos AWS traen el studentId canónico del Core: se resuelven contra la fuente "core"
    map_ref = db.collection("identityMap").document(f"{sig.get('identitySource', sig['source'])}#{sig['externalId']}")

    @firestore.transactional
    def run(tx):
        if processed_ref.get(transaction=tx).exists:
            return {"result": "DUPLICATE"}
        mapping = map_ref.get(transaction=tx)
        student_id, reason = domain.resolve_identity(mapping.to_dict() if mapping.exists else None)
        if reason:
            tx.set(db.collection("quarantine").document(event_id), {
                "reason": reason, "source": sig["source"], "externalRef": f"{sig['source']}#{sig['externalId']}",
                "signalType": sig["signalType"], "timestamp": _now(), "correlationId": correlation_id})
            tx.set(processed_ref, {"processedAt": _now(), "stage": "quarantine", "result": reason})
            return {"result": "QUARANTINE", "reason": reason}
        sref = db.collection("students").document(student_id)
        sig_ref = sref.collection("signals").document(f"{sig['source']}#{sig['signalType']}")
        existing = sig_ref.get(transaction=tx)
        student = sref.get(transaction=tx)
        if not domain.is_newer(existing.to_dict() if existing.exists else None, sig):
            tx.set(processed_ref, {"processedAt": _now(), "stage": "stale", "result": "IGNORED_STALE"})
            return {"result": "IGNORED_STALE", "studentId": student_id}
        version = int((student.to_dict() or {}).get("profileVersion", 0)) + 1 if student.exists else 1
        tx.set(sig_ref, {"signalType": sig["signalType"], "value": sig["value"], "source": sig["source"],
                         "observedAt": sig["observedAt"], "sourceVersion": int(sig.get("sourceVersion", 0)),
                         "eventId": event_id, "ingestedAt": _now()})
        tx.set(sref, {"studentId": student_id, "profileVersion": version, "riskPending": True,
                      "freshness": {sig["source"]: sig["observedAt"]}, "updatedAt": _now(),
                      "sourceRefs": {sig["source"]: sig["externalId"]}}, merge=True)
        tx.set(processed_ref, {"processedAt": _now(), "stage": "committed", "result": "APPLIED",
                               "studentId": student_id})
        return {"result": "APPLIED", "studentId": student_id, "profileVersion": version}

    return run(db.transaction())


@app.post("/push/e360")
def push_e360():
    platform.require_caller(request.headers, "ALLOWED_CALLERS")
    env, attrs = domain.decode_push(request.get_json(force=True))
    obs.reset(env.get("correlationId"), attrs.get("traceparent") or env.get("traceparent"))
    obs.bind(componentId=COMPONENT, eventId=env["eventId"])
    if env["eventType"] == "SignalObserved":
        sigs = [env["data"]]
    else:
        sigs = domain.signals_from_aws_event(env)
    results = []
    with obs.span("identity.process", eventType=env["eventType"]):
        for i, sig in enumerate(sigs):
            eid = env["eventId"] if len(sigs) == 1 else f"{env['eventId']}#{i}"
            res = process_signal(sig, eid, env.get("correlationId"))
            results.append(res)
            obs.milestone(COMPONENT, f"{env['eventType']} -> {res['result']}",
                          "SUCCESS" if res["result"] in ("APPLIED", "DUPLICATE", "IGNORED_STALE") else "REJECTED",
                          eventId=env["eventId"], origin=attrs.get("origin"))
            if res["result"] == "APPLIED":
                obs.milestone("gcp.firestore", "commit perfil + dedupe", eventId=env["eventId"])
                obs.log("INFO", "metric", metric="student_profiles_updated", value=1)
                if RISK_URL:
                    try:  # si falla, Scheduler recupera (riskPending=true)
                        platform.call_service(RISK_URL, "/evaluate", {"studentId": res["studentId"]})
                    except Exception as exc:  # noqa: BLE001
                        obs.log("WARNING", "risk_invoke_failed", errorType=type(exc).__name__)
    obs.flush()
    return {"ack": True, "results": results}  # 2xx sólo después del commit


# =================================================================== Motor de Riesgo
def evaluate(student_id: str) -> dict:
    db = platform.db()
    sref = db.collection("students").document(student_id)
    student = sref.get().to_dict() or {}
    signals = {}
    for doc in sref.collection("signals").stream():
        d = doc.to_dict()
        signals[d["signalType"]] = d
    result = domain.evaluate_risk(signals)
    sref.set({**result, "riskVersion": student.get("profileVersion", 0), "riskPending": False,
              "riskEvaluatedAt": _now()}, merge=True)
    obs.milestone(COMPONENT, f"risk {result['riskLevel']} {result['riskScore']}", studentId=student_id)
    obs.log("INFO", "metric", metric="risk_evaluated", value=1, level=result["riskLevel"])
    return {"studentId": student_id, **result}


@app.post("/evaluate")
def evaluate_one():
    platform.require_caller(request.headers, "ALLOWED_CALLERS")
    sid = (request.get_json(force=True) or {}).get("studentId", "")
    with obs.span("risk.evaluate", studentId=sid):
        out = evaluate(sid)
    obs.flush()
    return out


@app.post("/evaluate-pending")
def evaluate_pending():
    platform.require_caller(request.headers, "ALLOWED_CALLERS")
    docs = platform.db().collection("students").where("riskPending", "==", True).limit(50).stream()
    done = [evaluate(d.id)["studentId"] for d in docs]
    obs.milestone(COMPONENT, f"evaluate-pending ({len(done)})")
    obs.flush()
    return {"evaluated": done}


# =================================================================== API Estudiante 360
def _tutor_ctx(student_id: str) -> dict:
    platform.require_caller(request.headers, "ALLOWED_CALLERS")
    ctx = platform.delegated_context(request.headers)
    obs.bind(actorId=ctx["actorId"], correlationId=ctx.get("correlationId") or obs.context().get("correlationId"))
    if ctx["role"] != "Tutor" or student_id not in ctx.get("scope", []):
        raise platform.Forbidden("out_of_scope")
    return ctx


@app.get("/students/<student_id>")
def get_student(student_id: str):
    _tutor_ctx(student_id)
    sref = platform.db().collection("students").document(student_id)
    snap = sref.get()
    if not snap.exists:
        return err("NOT_FOUND", "Perfil no encontrado", 404)
    signals = [d.to_dict() for d in sref.collection("signals").stream()]
    profile = snap.to_dict()
    obs.milestone(COMPONENT, "GET /students", studentId=student_id)
    return {"studentId": student_id, "profile": profile, "signals": signals,
            "asOf": profile.get("updatedAt"), "historicalNote": "Históricos sintéticos (sin BigQuery en MVP)."}


@app.get("/students/<student_id>/interventions")
def list_interventions(student_id: str):
    _tutor_ctx(student_id)
    docs = platform.db().collection("students").document(student_id).collection("interventions").stream()
    items = sorted((d.to_dict() for d in docs), key=lambda x: x.get("createdAt", ""), reverse=True)
    return {"studentId": student_id, "items": items}


@app.post("/students/<student_id>/interventions")
def create_intervention(student_id: str):
    from google.cloud import firestore
    ctx = _tutor_ctx(student_id)
    body = request.get_json(force=True) or {}
    itype, note, key = body.get("type"), str(body.get("note", ""))[:500], body.get("idempotencyKey")
    if itype not in ("LLAMADA", "REUNION", "DERIVACION_BIENESTAR", "CORREO") or not key:
        return err("BAD_REQUEST", "type inválido o idempotencyKey ausente", 400)
    db = platform.db()
    iid = "INT-" + domain.sha256_hex(f"{ctx['actorId']}#{key}".encode())[:10].upper()
    iref = db.collection("students").document(student_id).collection("interventions").document(iid)

    @firestore.transactional
    def run(tx):
        if iref.get(transaction=tx).exists:
            return 200
        tx.set(iref, {"interventionId": iid, "tutorId": ctx["actorId"], "tutorName": ctx.get("name"),
                      "type": itype, "note": note, "status": "OPEN", "createdAt": _now(),
                      "correlationId": obs.context().get("correlationId")})
        _audit(tx, ctx["actorId"], "CREATE_INTERVENTION", f"{student_id}/{iid}", "OK")
        return 201

    status = run(db.transaction())
    obs.milestone(COMPONENT, "POST /interventions", studentId=student_id)
    # El riesgo NO cambia al registrar intervención (SPEC §4 I-02 regla 4)
    return {"interventionId": iid, "status": "OPEN"}, status


# =================================================================== Validación y Custodia
def custody_object(env: dict) -> dict:
    from google.api_core import exceptions as gexc
    from google.cloud import firestore
    d = env["data"]
    db = platform.db()
    processed_ref = db.collection("processedEvents").document(f"custody#{env['eventId']}")
    if processed_ref.get().exists:
        return {"result": "DUPLICATE"}
    temp_blob = platform.gcs().bucket(d["bucket"]).blob(d["objectName"], generation=int(d["generation"]))
    data = temp_blob.download_as_bytes()
    digest = domain.sha256_hex(data)
    if d.get("expectedHash") and d["expectedHash"] != digest:
        obs.milestone(COMPONENT, "hash de origen no coincide", "ERROR", errorCode="SOURCE_HASH_MISMATCH")
        db.collection("quarantine").document(env["eventId"]).set({"reason": "SOURCE_HASH_MISMATCH",
                                                                  "timestamp": _now()})
        processed_ref.set({"processedAt": _now(), "result": "SOURCE_HASH_MISMATCH"})
        return {"result": "SOURCE_HASH_MISMATCH"}
    name = f"custody/{d['studentId']}/{d['assessmentId']}/{d['evidenceId']}/v1"
    bucket = platform.gcs().bucket(CUSTODY_BUCKET)
    blob = bucket.blob(name)
    try:
        blob.upload_from_string(data, content_type=d.get("contentType"), if_generation_match=0)
        generation = blob.generation
    except gexc.PreconditionFailed:
        existing = bucket.get_blob(name)  # reintento idempotente: reconciliar objeto existente
        if domain.sha256_hex(existing.download_as_bytes()) != digest:
            raise
        generation = existing.generation
    obs.milestone("gcp.storage-custody", "objeto inmutable (ifGenerationMatch=0)", evidenceId=d["evidenceId"])
    eref = db.collection("evidence").document(d["evidenceId"])
    retention = bucket.retention_period or 0

    @firestore.transactional
    def run(tx):
        tx.set(eref, {"evidenceId": d["evidenceId"], "studentId": d["studentId"], "courseId": d["courseId"],
                      "assessmentId": d["assessmentId"], "attemptId": d.get("attemptId"), "source": d["source"],
                      "kind": d.get("kind"), "sourceId": d.get("sourceId"), "objectName": name,
                      "generation": int(generation), "sha256": digest, "hashOrigin":
                      "source+ingest" if d.get("expectedHash") else "ingest", "contentType": d.get("contentType"),
                      "sizeBytes": len(data), "collectedAt": d.get("collectedAt"), "custodiedAt": _now(),
                      "retentionSeconds": retention, "status": "CUSTODIED", "lastVerification": None,
                      "correlationId": env.get("correlationId")})
        tx.set(processed_ref, {"processedAt": _now(), "result": "CUSTODIED"})
        _audit(tx, "sa:custody", "CUSTODY", d["evidenceId"], "OK")

    run(db.transaction())
    obs.milestone("gcp.firestore", "catálogo + hash + auditoría", evidenceId=d["evidenceId"])
    return {"result": "CUSTODIED", "sha256": digest, "generation": int(generation)}


@app.post("/push/evidence")
def push_evidence():
    platform.require_caller(request.headers, "ALLOWED_CALLERS")
    env, attrs = domain.decode_push(request.get_json(force=True))
    obs.reset(env.get("correlationId"), attrs.get("traceparent"))
    obs.bind(componentId=COMPONENT, eventId=env["eventId"])
    with obs.span("custody.process", evidenceId=env["data"].get("evidenceId")):
        res = custody_object(env)
    obs.milestone(COMPONENT, f"EvidenceCollected -> {res['result']}", eventId=env["eventId"])
    obs.flush()
    return {"ack": True, **res}  # ACK sólo tras persistir objeto y catálogo


# =================================================================== API Evidencias
def _auditor_ctx(student_id: str | None) -> dict:
    platform.require_caller(request.headers, "ALLOWED_CALLERS")
    ctx = platform.delegated_context(request.headers)
    obs.bind(actorId=ctx["actorId"], correlationId=ctx.get("correlationId") or obs.context().get("correlationId"))
    if ctx["role"] != "Auditor" or (student_id is not None and student_id not in ctx.get("scope", [])):
        raise platform.Forbidden("out_of_scope")
    return ctx


@app.get("/evidence")
def list_evidence():
    sid = request.args.get("studentId", "")
    _auditor_ctx(sid)
    q = platform.db().collection("evidence").where("studentId", "==", sid)
    items = [d.to_dict() for d in q.stream()]
    for f in ("courseId", "assessmentId"):
        if request.args.get(f):
            items = [i for i in items if i.get(f) == request.args[f]]
    obs.milestone(COMPONENT, "GET /evidence", studentId=sid)
    return {"studentId": sid, "items": items, "completeness": domain.evidence_completeness(items),
            "retentionNote": "Retención de demo configurable, sin bloqueo irreversible (bucket lock desactivado)."}


@app.post("/evidence/<evidence_id>/verify")
def verify(evidence_id: str):
    from google.cloud import firestore
    db = platform.db()
    eref = db.collection("evidence").document(evidence_id)
    ev = eref.get().to_dict()
    if not ev:
        return err("NOT_FOUND", "Evidencia no encontrada", 404)
    ctx = _auditor_ctx(ev["studentId"])
    mode = (request.get_json(silent=True) or {}).get("mode", "custody")
    blob = platform.gcs().bucket(CUSTODY_BUCKET).blob(ev["objectName"], generation=ev["generation"])
    data = blob.download_as_bytes()
    target = "custodia"
    if mode == "tampered-copy":
        # Prueba negativa (AC16): copia alterada en bucket temporal; el original no se toca
        altered = data + b"\n[ALTERADO PARA PRUEBA]"
        copy = platform.gcs().bucket(TEMP_BUCKET).blob(f"tamper-tests/{evidence_id}-{secrets.token_hex(3)}")
        copy.upload_from_string(altered)
        data, target = copy.download_as_bytes(), f"copia de prueba {copy.name}"
    digest = domain.sha256_hex(data)
    result = "VERIFIED" if digest == ev["sha256"] else "MISMATCH"

    @firestore.transactional
    def run(tx):
        if mode == "custody":
            tx.update(eref, {"lastVerification": {"result": result, "checkedAt": _now(), "by": ctx["actorId"]}})
        _audit(tx, ctx["actorId"], f"VERIFY_{mode.upper()}", evidence_id, result)

    run(db.transaction())
    obs.milestone(COMPONENT, f"verify {mode} -> {result}", "SUCCESS" if result == "VERIFIED" else "ERROR",
                  evidenceId=evidence_id)
    obs.log("INFO", "metric", metric="evidence_verified" if result == "VERIFIED" else "evidence_mismatch", value=1)
    return {"evidenceId": evidence_id, "result": result, "target": target, "expectedSha256": ev["sha256"],
            "computedSha256": digest, "checkedAt": _now(), "downloadAllowed": result == "VERIFIED" and mode == "custody",
            "note": "SHA-256 demuestra integridad desde la ingesta; no equivale a firma digital."}


@app.get("/evidence/<evidence_id>/download")
def download(evidence_id: str):
    ev = platform.db().collection("evidence").document(evidence_id).get().to_dict()
    if not ev:
        return err("NOT_FOUND", "Evidencia no encontrada", 404)
    ctx = _auditor_ctx(ev["studentId"])
    last = ev.get("lastVerification") or {}
    if last.get("result") != "VERIFIED":
        return err("BUSINESS_RULE", "Verifique la integridad antes de descargar (o hubo MISMATCH)", 422)
    blob = platform.gcs().bucket(CUSTODY_BUCKET).blob(ev["objectName"])
    try:
        import google.auth
        import google.auth.transport.requests
        creds, _ = google.auth.default()
        creds.refresh(google.auth.transport.requests.Request())
        url = blob.generate_signed_url(version="v4", expiration=dt.timedelta(minutes=5), method="GET",
                                       service_account_email=os.environ["RUNTIME_SA"], access_token=creds.token)
        mode = "signed-url"
    except Exception as exc:  # noqa: BLE001 - alternativa si signBlob no está permitido
        obs.log("WARNING", "signed_url_unavailable", errorType=type(exc).__name__)
        ctype = ev.get("contentType", "application/octet-stream")
        url = f"data:{ctype};base64,{base64.b64encode(blob.download_as_bytes()).decode()}"
        mode = "inline-proxy"
    db = platform.db()
    db.collection("audit").add({"actorId": ctx["actorId"], "action": "DOWNLOAD", "targetId": evidence_id,
                                "result": mode, "timestamp": _now()})
    obs.milestone(COMPONENT, f"download ({mode})", evidenceId=evidence_id)
    return {"evidenceId": evidence_id, "url": url, "mode": mode, "expiresInSeconds": 300}


if __name__ == "__main__":  # pragma: no cover - ejecución local
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "8080")))
