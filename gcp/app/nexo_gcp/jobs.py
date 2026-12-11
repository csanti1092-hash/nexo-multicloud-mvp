"""Cloud Run Jobs: Ingesta SaaS/APIs (I-02) y Recolección de Evidencias (I-03).

Uso: ``python -m nexo_gcp.jobs ingest`` | ``python -m nexo_gcp.jobs evidence``

Ingesta (DS-04): por fuente, lee cursor persistente (Firestore), consulta
``GET /signals?cursor=`` (AWS mocks vía federación OIDC Google->AWS; Azure vía API
key), publica SignalObserved en Pub/Sub y avanza el cursor SÓLO tras publicar.

Recolección (DS-06, PAT14 Claim Check): descarga bytes antes de su expiración,
escribe objeto privado en bucket temporal y publica la REFERENCIA (bucket,
objeto, generación), nunca los bytes, en Pub/Sub Evidencias.
"""
from __future__ import annotations

import base64
import datetime as dt
import json
import os
import sys
from pathlib import Path

from . import obs, platform

TOPIC_E360 = os.environ.get("TOPIC_E360", "")
TOPIC_EVIDENCE = os.environ.get("TOPIC_EVIDENCE", "")
TEMP_BUCKET = os.environ.get("TEMP_BUCKET", "")
FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "seed.json"
AWS_SOURCES = ["lms", "finance", "crm", "jobs", "surveys"]
AZURE_SOURCES = ["support", "payments"]


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat().replace("+00:00", "Z")


def _envelope(event_type: str, event_id: str, data: dict, source: str) -> dict:
    return {"schemaVersion": 1, "eventId": event_id, "eventType": event_type, "source": source,
            "occurredAt": _now(), "correlationId": obs.context().get("correlationId"),
            "causationId": None, "aggregateId": data.get("externalId") or data.get("evidenceId"),
            "aggregateVersion": int(data.get("sourceVersion", 1)), "traceparent": obs.traceparent(), "data": data}


def bootstrap_identity() -> int:
    """Carga idempotente del mapa de identidades y perfiles base (datos ficticios)."""
    seed = json.loads(FIXTURES.read_text(encoding="utf-8"))
    db = platform.db()
    batch = db.batch()
    for m in seed["identityMap"]:
        batch.set(db.collection("identityMap").document(f"{m['source']}#{m['externalId']}"),
                  {**m, "version": 1}, merge=True)
    for st in seed["students"]:
        batch.set(db.collection("students").document(st["studentId"]),
                  {"studentId": st["studentId"], "name": st["name"], "program": st["program"],
                   "tutorId": st["tutorId"], "syntheticHistory": {"gpa2026I": 14.2, "creditsApproved": 96}},
                  merge=True)
    batch.commit()
    return len(seed["identityMap"])


def _fetch(source: str, cursor: str) -> dict:
    if source in AWS_SOURCES:
        path = "finance/changes" if source == "finance" else f"{source}/signals"
        return platform.aws_mock("GET", path, {"cursor": cursor})
    return platform.azure_api(f"{source}/signals", {"cursor": cursor})


def ingest() -> dict:
    db = platform.db()
    summary = {"identityMappings": bootstrap_identity()}
    for source in AWS_SOURCES + AZURE_SOURCES:
        ref = db.collection("sourceCheckpoints").document(f"{source}#ingest")
        cursor = (ref.get().to_dict() or {}).get("cursor", "0")
        try:
            page = _fetch(source, cursor)
        except Exception as exc:  # noqa: BLE001 - una fuente caída no detiene las demás
            obs.milestone("gcp.job-ingest", f"fuente {source} no disponible", "ERROR", errorCode=type(exc).__name__)
            summary[source] = "UNAVAILABLE"
            continue
        published = 0
        for item in page.get("items", []):
            event_id = f"sig-{item['sourceId']}-v{item['sourceVersion']}"
            platform.publish(TOPIC_E360, _envelope("SignalObserved", event_id, item, f"ingesta-{source}"))
            published += 1
        ref.set({"cursor": page.get("cursor", cursor), "updatedAt": _now()})  # avanza tras publicar
        origin = "mock-aws" if source in AWS_SOURCES else "azure"
        obs.milestone("gcp.job-ingest", f"{source}: {published} señales publicadas", origin=origin)
        summary[source] = published
    return summary


def collect_evidence(student_id: str, assessment_id: str) -> dict:
    bucket = platform.gcs().bucket(TEMP_BUCKET)
    out = {}
    sources = [("lms", "aws"), ("proctoring", "aws"), ("m365", "aws"), ("core", "aws"), ("support", "azure")]
    for source, cloud in sources:
        try:
            if cloud == "aws":
                listing = platform.aws_mock("GET", f"{source}/evidence", {"studentId": student_id,
                                                                          "assessmentId": assessment_id})
            else:
                listing = platform.azure_api("support/evidence", {"studentId": student_id,
                                                                  "assessmentId": assessment_id})
        except Exception as exc:  # noqa: BLE001
            obs.milestone("gcp.job-evidence", f"fuente {source} no disponible", "ERROR",
                          errorCode=type(exc).__name__)
            out[source] = "UNAVAILABLE"  # el expediente quedará INCOMPLETE, nunca simulado
            continue
        count = 0
        for meta in listing.get("items", []):
            ev_src_id = meta["evidenceSourceId"]
            if cloud == "aws":
                content = platform.aws_mock("GET", f"{source}/evidence/{ev_src_id}/content")
            else:
                content = platform.azure_api(f"support/evidence/{ev_src_id}/content")
            data = base64.b64decode(content["contentBase64"])
            evidence_id = f"EV-{source.upper()}-{ev_src_id}"
            blob = bucket.blob(f"incoming/{evidence_id}")
            blob.upload_from_string(data, content_type=meta.get("contentType"))
            ref = {"evidenceId": evidence_id, "bucket": TEMP_BUCKET, "objectName": blob.name,
                   "generation": str(blob.generation), "source": source, "kind": meta.get("kind"),
                   "sourceId": ev_src_id, "studentId": meta["studentId"], "courseId": meta["courseId"],
                   "assessmentId": meta["assessmentId"], "attemptId": meta.get("attemptId"),
                   "contentType": meta.get("contentType"), "collectedAt": _now(),
                   "sourceExpiresAt": meta.get("expiresAt"), "expectedHash": meta.get("sha256"),
                   "sourceVersion": meta.get("sourceVersion", 1)}
            platform.publish(TOPIC_EVIDENCE, _envelope("EvidenceCollected",
                                                       f"evc-{evidence_id}-g{blob.generation}", ref,
                                                       "recoleccion-evidencias"))
            count += 1
        obs.milestone("gcp.job-evidence", f"{source}: {count} piezas -> temporal + Pub/Sub",
                      origin="azure" if cloud == "azure" else "mock-aws")
        out[source] = count
    return out


def main(argv: list[str]) -> int:
    obs.init_tracing()
    mode = argv[1] if len(argv) > 1 else os.environ.get("JOB_MODE", "ingest")
    cid = os.environ.get("CORRELATION_ID") or f"COR-JOB-{mode.upper()}-{os.environ.get('CLOUD_RUN_EXECUTION', 'local')}"
    obs.reset(cid)
    component = "gcp.job-ingest" if mode == "ingest" else "gcp.job-evidence"
    obs.bind(componentId=component)
    with obs.span(f"job.{mode}"):
        if mode == "ingest":
            result = ingest()
        else:
            result = collect_evidence(os.environ.get("TARGET_STUDENT", "NX-001"),
                                      os.environ.get("TARGET_ASSESSMENT", "ASMT-101"))
    obs.milestone(component, f"job {mode} finalizado", detail=json.dumps(result))
    obs.flush()  # flush de spans al cerrar el job (SPEC §10)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
