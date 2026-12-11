"""Sistemas corporativos simulados con estado persistente (SPEC §6.1, capa 5).

Expuestos en API Gateway bajo ``/mock/{proxy+}`` con autorización **AWS_IAM**:
sólo roles de esta cuenta (Lambdas de integración) y el rol federado de los
Cloud Run Jobs de GCP (OIDC Google -> AWS STS) pueden invocarlos.

Sistemas: Core Académico (``core``), Core Financiero (``finance``), LMS (``lms``),
Salesforce CRM (``crm``), Bolsa laboral (``jobs``), Encuestas (``surveys``),
Proctoring (``proctoring``), Microsoft 365 (``m365``) y Pagos de contingencia
(``payments``; sólo si ``payments_provider = "aws-mock"``). Atención y Reclamos y
Pagos Digitales viven en Azure (``azure/payments_app``).

Escenarios de fallo (configurados sólo por el Administrador, SPEC §6):
``happy``, ``transient`` (2 fallos 503 y recuperación), ``definitive`` (rechazo
confirmado), ``uncertain`` (registra y pierde respuesta / incierto persistente),
``lost_response`` (registra y responde 503 una vez), ``core_down`` (Core caído
para AC01).
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import time
from functools import lru_cache
from pathlib import Path

from ..common import config, ddb, obs, timeline
from ..common.http import ApiError, api_handler, body_json, respond

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "seed.json"
ACTIVE_RUN_KEY = {"PK": "CONFIG", "SK": "ACTIVE_RUN"}


@lru_cache(maxsize=1)
def seed() -> dict:
    return json.loads(FIXTURES.read_text(encoding="utf-8"))


def tbl():
    return ddb.table(config.TABLE_MOCK())


def active_run() -> str:
    item = tbl().get_item(Key=ACTIVE_RUN_KEY).get("Item")
    return (item or {}).get("runId", "DEMO")


def pk(run: str, entity: str) -> str:
    return f"RUN#{run}#{entity}"


def _get(run: str, entity: str, sk: str, consistent=True) -> dict | None:
    item = tbl().get_item(Key={"PK": pk(run, entity), "SK": sk}, ConsistentRead=consistent).get("Item")
    return ddb.from_ddb(item) if item else None


def _bump_counter(run: str, name: str) -> int:
    resp = tbl().update_item(Key={"PK": pk(run, "COUNTER"), "SK": name},
                             UpdateExpression="ADD #c :one", ExpressionAttributeNames={"#c": "count"},
                             ExpressionAttributeValues={":one": 1}, ReturnValues="UPDATED_NEW")
    return int(resp["Attributes"]["count"])


def scenario(run: str) -> dict:
    return _get(run, "SCENARIO", "ACTIVE") or {"scenario": "happy"}


def _core_guard(run: str, operation: str) -> None:
    _bump_counter(run, "core-calls")
    if scenario(run).get("scenario") == "core_down":
        timeline.record("mock.core-academic", operation, "ERROR", origin="mock", error_code="CORE_UNAVAILABLE")
        raise ApiError("UNAVAILABLE", "Core Académico no disponible (escenario core_down)", True)


# ------------------------------------------------------------------ reset/seed
def reset(run: str) -> dict:
    """Carga fixtures en un runId nuevo (reinicio idempotente, SPEC §7)."""
    s = seed()
    term = s["term"]
    with tbl().batch_writer() as bw:
        for sec in s["sections"]:
            bw.put_item(Item=ddb.to_ddb({"PK": pk(run, "SECTION"), "SK": sec["sectionId"], **sec,
                                         "term": term, "seats": sec["capacity"], "version": 1}))
        for st in s["students"]:
            bw.put_item(Item=ddb.to_ddb({"PK": pk(run, "STUDENT"), "SK": st["studentId"], **st}))
        for acc in s["accounts"]:
            bw.put_item(Item=ddb.to_ddb({"PK": pk(run, "ACCOUNT"), "SK": acc["studentId"], **acc,
                                         "version": 1, "observedAt": ddb.now_iso()}))
        bw.put_item(Item={"PK": pk(run, "SCENARIO"), "SK": "ACTIVE", "scenario": "happy"})
    tbl().put_item(Item={**ACTIVE_RUN_KEY, "runId": run, "updatedAt": ddb.now_iso()})
    # Vista CQRS inicial (proyección de snapshot del Core, origen seed)
    offer = ddb.table(config.TABLE_OFFER())
    with offer.batch_writer() as bw:
        for sec in s["sections"]:
            bw.put_item(Item=ddb.to_ddb({
                "term": term, "sectionId": sec["sectionId"], "courseId": sec["courseId"],
                "name": sec["name"], "credits": sec["credits"], "priceCents": sec["priceCents"],
                "schedule": sec["schedule"], "teacher": sec["teacher"], "prereqs": sec["prereqs"],
                "capacity": sec["capacity"], "availableSeats": sec["capacity"], "sourceVersion": 1,
                "runId": run, "asOf": ddb.now_iso(), "projectedFrom": "seed"}))
    return {"runId": run, "sections": len(s["sections"]), "students": len(s["students"])}


# ------------------------------------------------------------------ helpers dominio
def _overlap(a: dict, b: dict) -> bool:
    return a["day"] == b["day"] and a["start"] < b["end"] and b["start"] < a["end"]


def schedule_conflicts(sections: list[dict]) -> list[list[str]]:
    """Pares de secciones con cruce de horario (V4: horario con cruces)."""
    out = []
    for i, x in enumerate(sections):
        for y in sections[i + 1:]:
            if any(_overlap(a, b) for a in x["schedule"] for b in y["schedule"]):
                out.append([x["sectionId"], y["sectionId"]])
    return out


def _registered_sections(run: str, student_id: str) -> list[dict]:
    resp = tbl().query(KeyConditionExpression="PK = :p", ExpressionAttributeValues={":p": pk(run, "REGISTRATION")})
    ids = []
    for it in resp.get("Items", []):
        if it.get("studentId") == student_id and it.get("status") == "REGISTERED":
            ids += list(it.get("sectionIds", []))
    return [s for s in (_get(run, "SECTION", sid) for sid in ids) if s]


def eligibility(run: str, body: dict) -> dict:
    _core_guard(run, "eligibility")
    student = _get(run, "STUDENT", body["studentId"])
    if not student:
        raise ApiError("NOT_FOUND", "Estudiante no existe en Core")
    reasons = []
    sections = []
    for sid in body.get("sectionIds", []):
        sec = _get(run, "SECTION", sid)
        if not sec:
            reasons.append({"code": "SECTION_NOT_FOUND", "sectionId": sid})
            continue
        sections.append(sec)
        missing = [c for c in sec.get("prereqs", []) if c not in student.get("completedCourses", [])]
        if missing:
            reasons.append({"code": "PREREQUISITE_MISSING", "sectionId": sid, "missing": missing})
    already = _registered_sections(run, body["studentId"])
    already_ids = {s["sectionId"] for s in already}
    for s in sections:
        if s["sectionId"] in already_ids:
            reasons.append({"code": "ALREADY_ENROLLED", "sectionId": s["sectionId"]})
    for a, b in schedule_conflicts(sections + [s for s in already if s["sectionId"] not in
                                                {x["sectionId"] for x in sections}]):
        reasons.append({"code": "SCHEDULE_CONFLICT", "sections": [a, b]})
    # Deuda: autoridad Core Financiero (consulta interna)
    acc = _get(run, "ACCOUNT", body["studentId"]) or {}
    if int(acc.get("blockingDebtCents", 0)) > 0:
        reasons.append({"code": "BLOCKING_DEBT", "amountCents": int(acc["blockingDebtCents"])})
    total = sum(int(s["priceCents"]) for s in sections)
    return {"eligible": not reasons, "reasons": reasons, "totalCents": total,
            "nonBlockingDebtCents": int(acc.get("overdueDebtCents", 0)) if not acc.get("blockingDebtCents") else 0,
            "sections": [{"sectionId": s["sectionId"], "priceCents": s["priceCents"], "credits": s["credits"],
                          "name": s["name"], "schedule": s["schedule"]} for s in sections]}


def reserve(run: str, body: dict) -> tuple[int, dict]:
    """Reserva atómica all-or-nothing, sin cupo negativo, idempotente por reservationId."""
    _core_guard(run, "reserve")
    rid = body["reservationId"]
    existing = _get(run, "RESERVATION", rid)
    if existing:
        return 200, existing
    ttl = int(body.get("ttlSeconds", 120))
    tname = config.TABLE_MOCK()
    tx = []
    for sid in body["sectionIds"]:
        tx.append(ddb.update_tx(tname, {"PK": pk(run, "SECTION"), "SK": sid},
                                "SET seats = seats - :one, version = version + :one",
                                "seats >= :one", {}, {":one": 1}))
    reservation = {"PK": pk(run, "RESERVATION"), "SK": rid, "reservationId": rid,
                   "studentId": body["studentId"], "sectionIds": body["sectionIds"], "status": "ACTIVE",
                   "createdAt": ddb.now_iso(), "expiresAt": ddb.epoch() + ttl}
    tx.append(ddb.put_tx(tname, reservation, "attribute_not_exists(PK)"))
    try:
        ddb.transact(tx)
    except Exception as exc:  # noqa: BLE001
        if ddb.is_conditional_failure(exc):
            again = _get(run, "RESERVATION", rid)
            if again:
                return 200, again
            codes = ddb.cancellation_codes(exc)
            full = [sid for sid, c in zip(body["sectionIds"], codes, strict=False) if c == "ConditionalCheckFailed"]
            raise ApiError("CONFLICT", "Sin cupos disponibles", details={"reason": "NO_SEATS", "sections": full}) from exc
        raise
    out = _get(run, "RESERVATION", rid)
    out["sections"] = [_seat_view(run, sid) for sid in body["sectionIds"]]
    return 201, out


def _seat_view(run: str, sid: str) -> dict:
    s = _get(run, "SECTION", sid)
    return {"sectionId": sid, "availableSeats": int(s["seats"]), "version": int(s["version"])}


def release(run: str, rid: str) -> dict:
    _core_guard(run, "release")
    res = _get(run, "RESERVATION", rid)
    if not res:
        raise ApiError("NOT_FOUND", "Reserva no existe")
    if res["status"] in ("RELEASED",):
        res["sections"] = [_seat_view(run, sid) for sid in res["sectionIds"]]
        return res  # idempotente
    if res["status"] == "CONSUMED":
        raise ApiError("CONFLICT", "Reserva ya consumida por un registro oficial")
    tname = config.TABLE_MOCK()
    tx = [ddb.update_tx(tname, {"PK": pk(run, "RESERVATION"), "SK": rid}, "SET #s = :r, releasedAt = :t",
                        "#s IN (:a, :p)", {"#s": "status"},
                        {":r": "RELEASED", ":t": ddb.now_iso(), ":a": "ACTIVE", ":p": "PROTECTED"})]
    for sid in res["sectionIds"]:
        tx.append(ddb.update_tx(tname, {"PK": pk(run, "SECTION"), "SK": sid},
                                "SET seats = seats + :one, version = version + :one",
                                None, {}, {":one": 1}))
    try:
        ddb.transact(tx)
    except Exception as exc:  # noqa: BLE001
        if not ddb.is_conditional_failure(exc):
            raise
    out = _get(run, "RESERVATION", rid)
    out["sections"] = [_seat_view(run, sid) for sid in res["sectionIds"]]
    return out


def protect(run: str, rid: str) -> dict:
    """Tras pago confirmado la reserva no expira por TTL (SPEC §4 I-01 regla 2)."""
    tbl().update_item(Key={"PK": pk(run, "RESERVATION"), "SK": rid}, UpdateExpression="SET #s = :p",
                      ConditionExpression="#s IN (:a, :p)", ExpressionAttributeNames={"#s": "status"},
                      ExpressionAttributeValues={":p": "PROTECTED", ":a": "ACTIVE"})
    return _get(run, "RESERVATION", rid)


def register(run: str, body: dict, correlation_id: str | None) -> tuple[int, dict]:
    """Registro oficial idempotente por registerId; aplica el escenario de fallo."""
    _core_guard(run, "register")
    reg_id = body["registerId"]
    existing = _get(run, "REGISTRATION", reg_id)
    sc = scenario(run).get("scenario", "happy")
    counter = _bump_counter(run, f"register#{reg_id}")
    if existing and existing["status"] == "REGISTERED":
        if sc == "uncertain":  # incierto persistente: registra pero nunca confirma
            timeline.record("mock.core-academic", "register", "ERROR", origin="mock", attempt=counter,
                            error_code="CORE_TIMEOUT_UNCERTAIN", correlation_id=correlation_id)
            raise ApiError("UNAVAILABLE", "Timeout del Core (resultado incierto)", True)
        return 200, existing
    if sc == "transient" and counter <= 2:
        timeline.record("mock.core-academic", "register", "ERROR", origin="mock", attempt=counter,
                        error_code="CORE_UNAVAILABLE", correlation_id=correlation_id)
        raise ApiError("UNAVAILABLE", "Core Académico no disponible (fallo transitorio inyectado)", True)
    if sc == "definitive":
        if not existing:
            rej = {"PK": pk(run, "REGISTRATION"), "SK": reg_id, "registerId": reg_id, "status": "REJECTED",
                   "reason": "SECTION_CANCELLED", "studentId": body["studentId"],
                   "sectionIds": body["sectionIds"], "decidedAt": ddb.now_iso()}
            try:
                tbl().put_item(Item=ddb.to_ddb(rej), ConditionExpression="attribute_not_exists(PK)")
            except Exception as exc:  # noqa: BLE001
                if not ddb.is_conditional_failure(exc):
                    raise
            existing = _get(run, "REGISTRATION", reg_id)
        timeline.record("mock.core-academic", "register", "ERROR", origin="mock", attempt=counter,
                        error_code="REGISTRATION_REJECTED", correlation_id=correlation_id)
        return 422, existing
    tname = config.TABLE_MOCK()
    reg = {"PK": pk(run, "REGISTRATION"), "SK": reg_id, "registerId": reg_id, "status": "REGISTERED",
           "studentId": body["studentId"], "sectionIds": body["sectionIds"],
           "reservationId": body.get("reservationId"), "registeredAt": ddb.now_iso()}
    tx = [ddb.put_tx(tname, reg, "attribute_not_exists(PK)")]
    if body.get("reservationId"):
        tx.append(ddb.update_tx(tname, {"PK": pk(run, "RESERVATION"), "SK": body["reservationId"]},
                                "SET #s = :c", "#s IN (:a, :p)", {"#s": "status"},
                                {":c": "CONSUMED", ":a": "ACTIVE", ":p": "PROTECTED"}))
    try:
        ddb.transact(tx)
    except Exception as exc:  # noqa: BLE001
        if not ddb.is_conditional_failure(exc):
            raise
    if sc in ("lost_response", "uncertain"):
        # Se registró, pero la respuesta "se pierde": el procesador debe consultar por registerId
        timeline.record("mock.core-academic", "register", "ERROR", origin="mock", attempt=counter,
                        error_code="CORE_TIMEOUT_AFTER_COMMIT", correlation_id=correlation_id)
        raise ApiError("UNAVAILABLE", "Timeout del Core después de registrar", True)
    timeline.record("mock.core-academic", "register", "SUCCESS", origin="mock", attempt=counter,
                    correlation_id=correlation_id)
    return 201, _get(run, "REGISTRATION", reg_id)


def get_registration(run: str, reg_id: str) -> tuple[int, dict]:
    _core_guard(run, "get-registration")
    reg = _get(run, "REGISTRATION", reg_id)
    if not reg:
        raise ApiError("NOT_FOUND", "Registro no existe")
    if scenario(run).get("scenario") == "uncertain":
        raise ApiError("UNAVAILABLE", "Core no responde consulta (incierto)", True)
    return 200, reg


# ------------------------------------------------------------------ fuentes I-02 / I-03
def _signals(run: str, source: str, cursor: int) -> dict:
    items = seed()["signals"].get(source, [])
    now = time.time()
    out = []
    for it in items:
        if it["seq"] <= cursor:
            continue
        observed = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - it["observedDaysAgo"] * 86400))
        out.append({"source": source, "sourceId": f"{source}-{it['seq']}", "externalId": it["externalId"],
                    "signalType": it["signalType"], "value": it["value"], "sourceVersion": it["sourceVersion"],
                    "observedAt": observed})
    next_cursor = max([cursor] + [it["seq"] for it in items])
    return {"items": out, "cursor": str(next_cursor)}


def _finance_signals(run: str, cursor: int) -> dict:
    data = _signals(run, "finance", cursor)
    # Saldo actual del Core Financiero (actualizado por pagos/reversas) prevalece
    for it in data["items"]:
        acc = next((a for a in seed()["accounts"] if a["accountId"] == it["externalId"]), None)
        if acc:
            live = _get(run, "ACCOUNT", acc["studentId"]) or {}
            it["value"] = int(live.get("overdueDebtCents", it["value"]))
    return data


def _evidence_list(source: str, student_id: str | None, assessment_id: str | None) -> list[dict]:
    out = []
    for ev in seed()["evidence"]:
        if ev["source"] != source:
            continue
        if student_id and ev["studentId"] != student_id:
            continue
        if assessment_id and ev["assessmentId"] != assessment_id:
            continue
        content = ev["content"].encode()
        out.append({k: ev[k] for k in ("evidenceSourceId", "source", "kind", "studentId", "courseId",
                                       "assessmentId", "attemptId", "contentType")} | {
            "sourceVersion": 1, "sizeBytes": len(content),
            "expiresAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + ev["expiresInHours"] * 3600)),
            **({"sha256": hashlib.sha256(content).hexdigest()} if ev.get("provideHash") else {}),
        })
    return out


def _evidence_content(source: str, ev_id: str) -> dict:
    ev = next((e for e in seed()["evidence"] if e["source"] == source and e["evidenceSourceId"] == ev_id), None)
    if not ev:
        raise ApiError("NOT_FOUND", "Evidencia no existe")
    return {"evidenceSourceId": ev_id, "contentType": ev["contentType"],
            "contentBase64": base64.b64encode(ev["content"].encode()).decode()}


# ------------------------------------------------------------------ pagos contingencia
def payments(run: str, method: str, parts: list[str], body: dict) -> tuple[int, dict]:
    """Contrato idéntico a Azure Pagos Digitales (sólo si payments_provider=aws-mock)."""
    if method == "POST" and parts == ["payment-orders"]:
        oid = body["paymentOrderId"]
        cur = _get(run, "PAYORDER", oid)
        if cur:
            return 200, cur
        order = {"PK": pk(run, "PAYORDER"), "SK": oid, "paymentOrderId": oid, "amountCents": int(body["amountCents"]),
                 "currency": body.get("currency", "PEN"), "status": "CREATED", "payerRef": body.get("payerRef"),
                 "requestId": body.get("requestId"), "captures": 0, "createdAt": ddb.now_iso()}
        tbl().put_item(Item=ddb.to_ddb(order), ConditionExpression="attribute_not_exists(PK)")
        return 201, ddb.from_ddb(order)
    if method == "POST" and len(parts) == 3 and parts[2] == "capture":
        oid = parts[1]
        try:
            tbl().update_item(Key={"PK": pk(run, "PAYORDER"), "SK": oid},
                              UpdateExpression="SET #s = :c, captures = captures + :one, capturedAt = :t, paymentId = :p",
                              ConditionExpression="#s = :created", ExpressionAttributeNames={"#s": "status"},
                              ExpressionAttributeValues={":c": "CAPTURED", ":one": 1, ":t": ddb.now_iso(),
                                                         ":p": "PAY-" + oid[-10:], ":created": "CREATED"})
        except Exception as exc:  # noqa: BLE001
            if not ddb.is_conditional_failure(exc):
                raise
        return 200, _get(run, "PAYORDER", oid)
    if method == "GET" and len(parts) == 2 and parts[0] == "payment-orders":
        o = _get(run, "PAYORDER", parts[1])
        if not o:
            raise ApiError("NOT_FOUND", "Orden no existe")
        return 200, o
    if method == "POST" and parts == ["refunds"]:
        oid = body["paymentOrderId"]
        try:
            tbl().update_item(Key={"PK": pk(run, "PAYORDER"), "SK": oid},
                              UpdateExpression="SET #s = :r, refundId = :rid, refundedAt = :t",
                              ConditionExpression="#s = :c", ExpressionAttributeNames={"#s": "status"},
                              ExpressionAttributeValues={":r": "REFUNDED", ":rid": body["refundId"],
                                                         ":t": ddb.now_iso(), ":c": "CAPTURED"})
        except Exception as exc:  # noqa: BLE001
            if not ddb.is_conditional_failure(exc):
                raise
        return 200, _get(run, "PAYORDER", oid)
    raise ApiError("NOT_FOUND", "Ruta de pagos mock no existe")


# ------------------------------------------------------------------ router
@api_handler
def handler(event, context):
    method = event["httpMethod"]
    path = (event.get("pathParameters") or {}).get("proxy", "")
    parts = [p for p in path.split("/") if p]
    qs = event.get("queryStringParameters") or {}
    hdr_run = {k.lower(): v for k, v in (event.get("headers") or {}).items()}.get("x-run-id")
    run = hdr_run or active_run()
    body = body_json(event) if method in ("POST", "PUT") else {}
    system, rest = (parts[0], parts[1:]) if parts else ("", [])
    cid = obs.context().get("correlationId")
    obs.bind(mockSystem=system, runId=run)

    if system == "admin" and rest == ["reset"] and method == "POST":
        return respond(200, reset(body.get("runId") or f"RUN-{time.strftime('%Y%m%d-%H%M%S', time.gmtime())}"))
    if system == "admin" and rest == ["scenario"] and method == "POST":
        sc = body.get("scenario", "happy")
        if sc not in {"happy", "transient", "definitive", "uncertain", "lost_response", "core_down",
                      "duplicate_webhook", "relay_failure"}:
            raise ApiError("BAD_REQUEST", "Escenario no permitido")
        tbl().put_item(Item={"PK": pk(run, "SCENARIO"), "SK": "ACTIVE", "scenario": sc, "updatedAt": ddb.now_iso()})
        return respond(200, {"runId": run, "scenario": sc})
    if system == "admin" and rest == ["state"] and method == "GET":
        counters = tbl().query(KeyConditionExpression="PK = :p", ExpressionAttributeValues={":p": pk(run, "COUNTER")})
        sections = tbl().query(KeyConditionExpression="PK = :p", ExpressionAttributeValues={":p": pk(run, "SECTION")})
        return respond(200, {"runId": run, "scenario": scenario(run).get("scenario"),
                             "counters": {c["SK"]: int(c["count"]) for c in counters.get("Items", [])},
                             "sections": [{"sectionId": s["SK"], "seats": int(s["seats"]), "version": int(s["version"])}
                                          for s in sections.get("Items", [])]})

    if system == "core":
        if rest == ["sections"] and method == "GET":
            _core_guard(run, "sections")
            items = tbl().query(KeyConditionExpression="PK = :p", ExpressionAttributeValues={":p": pk(run, "SECTION")})
            return respond(200, {"sections": ddb.from_ddb(items.get("Items", []))})
        if rest == ["eligibility"] and method == "POST":
            return respond(200, eligibility(run, body))
        if rest == ["reservations"] and method == "POST":
            status, out = reserve(run, body)
            return respond(status, out)
        if len(rest) == 2 and rest[0] == "reservations" and method == "GET":
            r = _get(run, "RESERVATION", rest[1])
            if not r:
                raise ApiError("NOT_FOUND", "Reserva no existe")
            return respond(200, r)
        if len(rest) == 3 and rest[0] == "reservations" and rest[2] == "release" and method == "POST":
            return respond(200, release(run, rest[1]))
        if len(rest) == 3 and rest[0] == "reservations" and rest[2] == "protect" and method == "POST":
            return respond(200, protect(run, rest[1]))
        if rest == ["registrations"] and method == "POST":
            status, out = register(run, body, cid)
            return respond(status, out)
        if len(rest) == 2 and rest[0] == "registrations" and method == "GET":
            status, out = get_registration(run, rest[1])
            return respond(status, out)
        if rest == ["evidence"] and method == "GET":
            return respond(200, {"items": _evidence_list("core", qs.get("studentId"), qs.get("assessmentId"))})
        if len(rest) == 3 and rest[0] == "evidence" and rest[2] == "content":
            return respond(200, _evidence_content("core", rest[1]))

    if system == "finance":
        if len(rest) == 2 and rest[0] == "accounts" and method == "GET":
            acc = _get(run, "ACCOUNT", rest[1])
            if not acc:
                raise ApiError("NOT_FOUND", "Cuenta no existe")
            return respond(200, acc)
        if rest == ["ledger"] and method == "POST":
            # Actualización financiera idempotente tras pago/reversa (integración 25, SUP-01/02)
            entry_id = body["entryId"]
            try:
                tbl().put_item(Item=ddb.to_ddb({"PK": pk(run, "LEDGER"), "SK": entry_id, **body,
                                                "postedAt": ddb.now_iso()}),
                               ConditionExpression="attribute_not_exists(PK)")
                status = 201
            except Exception as exc:  # noqa: BLE001
                if not ddb.is_conditional_failure(exc):
                    raise
                status = 200
            return respond(status, {"entryId": entry_id, "duplicate": status == 200})
        if rest == ["changes"]:
            return respond(200, _finance_signals(run, int(qs.get("cursor") or 0)))

    if system in ("lms", "crm", "jobs", "surveys") and rest == ["signals"]:
        return respond(200, _signals(run, system, int(qs.get("cursor") or 0)))

    if system == "lms":
        if len(rest) == 2 and rest[0] == "enrollments" and method == "PUT":
            reg_id = rest[1]
            tbl().put_item(Item=ddb.to_ddb({"PK": pk(run, "LMS"), "SK": reg_id, **body, "upsertedAt": ddb.now_iso()}))
            _bump_counter(run, "lms-upserts")
            return respond(200, {"registerId": reg_id, "status": "SYNCED"})
        if len(rest) == 2 and rest[0] == "enrollments" and method == "GET":
            item = _get(run, "LMS", rest[1])
            if not item:
                raise ApiError("NOT_FOUND", "No existe en LMS")
            return respond(200, item)

    if system in ("lms", "proctoring", "m365"):
        if rest == ["evidence"] and method == "GET":
            return respond(200, {"items": _evidence_list(system, qs.get("studentId"), qs.get("assessmentId"))})
        if len(rest) == 3 and rest[0] == "evidence" and rest[2] == "content":
            return respond(200, _evidence_content(system, rest[1]))

    if system == "payments":
        status, out = payments(run, method, rest, body)
        return respond(status, out)

    raise ApiError("NOT_FOUND", f"Ruta mock no existe: {method} /{path}")


# Uso directo (sin API Gateway) desde scripts de prueba locales
if __name__ == "__main__":  # pragma: no cover
    print(json.dumps(seed()["sections"][0], indent=2))
    print(os.environ.get("TABLE_MOCK"))
