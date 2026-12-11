"""Reglas puras de I-02 / I-03 (sin dependencias de nube; probadas en gcp/tests).

- Motor de riesgo determinístico (SPEC §4 I-02 regla 3)
- Resolución de identidad canónica (regla 1) y control de versiones por fuente (regla 2)
- Completitud de expediente (I-03 regla 1)
- Decodificación de push Pub/Sub y validación de envelope (§6.2)
"""
from __future__ import annotations

import base64
import hashlib
import json

RISK_RULES = [
    # (factor, signalType, predicate, points, descripción)
    ("LMS_INACTIVITY", "lms_days_without_access", lambda v: v is not None and float(v) >= 7, 40,
     "Sin conexión al LMS >= 7 días"),
    ("OVERDUE_DEBT", "overdue_debt_cents", lambda v: v is not None and float(v) > 0, 30, "Deuda vencida > 0"),
    ("WITHDRAWAL_OPEN", "withdrawal_request", lambda v: v == "OPEN", 30, "Solicitud de retiro abierta"),
]
REQUIRED_EVIDENCE = [("lms", "activity"), ("lms", "partial_grade"), ("proctoring", "supervision"),
                     ("m365", "rubric"), ("core", "official_grade"), ("support", "claim")]
ENVELOPE_REQUIRED = ("schemaVersion", "eventId", "eventType", "source", "occurredAt", "correlationId", "data")


def evaluate_risk(signals: dict[str, dict]) -> dict:
    """signals: {signalType: {value, source, observedAt}} -> score, nivel, factores, flags."""
    score, factors, missing = 0, [], []
    for factor, stype, pred, points, desc in RISK_RULES:
        sig = signals.get(stype)
        if sig is None:
            missing.append(stype)
            continue
        hit = bool(pred(sig.get("value")))
        factors.append({"factor": factor, "description": desc, "points": points if hit else 0, "applied": hit,
                        "value": sig.get("value"), "source": sig.get("source"), "observedAt": sig.get("observedAt")})
        score += points if hit else 0
    level = "ALTO" if score >= 60 else "MEDIO" if score >= 30 else "BAJO"
    flags = ["INCOMPLETE"] if missing else []
    return {"riskScore": score, "riskLevel": level, "factors": factors, "riskFlags": flags,
            "missingSignals": missing,
            "disclaimer": "Indicador de apoyo; no constituye decisión académica automática."}


def resolve_identity(mapping: dict | None) -> tuple[str | None, str | None]:
    """Devuelve (studentId, motivoCuarentena). Nunca fusiona por nombre."""
    if mapping is None:
        return None, "UNKNOWN_IDENTITY"
    if not mapping.get("confirmed"):
        return None, "AMBIGUOUS_UNCONFIRMED_MAPPING"
    return mapping["studentId"], None


def is_newer(existing: dict | None, incoming: dict) -> bool:
    """Versión por fuente/entidad: un evento viejo no reemplaza un dato más reciente."""
    if existing is None:
        return True
    ev, iv = int(existing.get("sourceVersion", 0)), int(incoming.get("sourceVersion", 0))
    if iv != ev:
        return iv > ev
    return str(incoming.get("observedAt", "")) > str(existing.get("observedAt", ""))


def decode_push(body: dict) -> tuple[dict, dict]:
    """Push Pub/Sub: {message:{data(base64), attributes, messageId}} -> (envelope, attributes)."""
    msg = body.get("message") or {}
    data = json.loads(base64.b64decode(msg.get("data", "")).decode() or "{}")
    missing = [k for k in ENVELOPE_REQUIRED if k not in data]
    if missing:
        raise ValueError(f"envelope inválido: faltan {missing}")
    return data, msg.get("attributes") or {}


def signals_from_aws_event(env: dict) -> list[dict]:
    """Eventos AWS (EnrollmentConfirmed, PaymentConfirmed, ...) -> señales canónicas."""
    d = env["data"]
    base = {"source": "core", "identitySource": "core", "externalId": d.get("studentId"), "observedAt": env["occurredAt"],
            "sourceVersion": int(env.get("aggregateVersion", 0)), "correlationId": env.get("correlationId")}
    t = env["eventType"]
    if t == "EnrollmentConfirmed":
        return [{**base, "signalType": "enrollment_status",
                 "value": {"status": "ENROLLED", "term": d.get("term"), "registrationId": d.get("registrationId"),
                           "sections": [s.get("sectionId") for s in d.get("sections", [])]}}]
    if t in ("PaymentConfirmed", "PaymentRefunded"):
        return [{**base, "source": "payments-aws", "signalType": "last_payment",
                 "value": {"status": "CAPTURED" if t == "PaymentConfirmed" else "REFUNDED",
                           "amountCents": d.get("amountCents"), "orderId": d.get("orderId")}}]
    if t == "EnrollmentRejected":
        return [{**base, "signalType": "enrollment_status", "value": {"status": "REJECTED", "reason": d.get("reason")}}]
    return []


def evidence_completeness(items: list[dict]) -> dict:
    present = {(i.get("source"), i.get("kind")) for i in items if i.get("status") == "CUSTODIED"}
    missing = [{"source": s, "kind": k} for s, k in REQUIRED_EVIDENCE if (s, k) not in present]
    return {"status": "COMPLETE" if not missing else "INCOMPLETE", "missing": missing}


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
