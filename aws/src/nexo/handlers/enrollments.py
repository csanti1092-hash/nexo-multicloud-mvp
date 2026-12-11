"""Inicio / Consulta SAGA (F02, F05; PAT12 Asynchronous Request-Reply).

Rutas:
- ``POST /v1/enrollments``  -> 202 + requestId (multi-curso, un solo cobro)
- ``GET  /v1/enrollments``  -> solicitudes propias (Student) o por alumno (HelpDesk/Admin)
- ``GET  /v1/enrollments/{id}`` -> estado y hitos (propietario / HelpDesk / Admin)
- ``POST /v1/enrollments/{id}/pay`` -> captura idempotente de la orden existente
- ``GET  /v1/me/schedule`` -> horario del alumno con cruces (V4)

El studentId sale SIEMPRE del token (authorizer), nunca del payload. El importe
lo calcula el backend a partir del Core (no se acepta importe del cliente).
"""
from __future__ import annotations

import json
import os
import secrets
import time

from boto3.dynamodb.conditions import Key

from ..common import aws_http, config, ddb, domain, events, idempotency, obs, timeline
from ..common.http import ApiError, api_handler, body_json, headers, principal, require_role, respond

MAX_SECTIONS = 6


def _sfn():
    import boto3
    return boto3.client("stepfunctions")


def _active_run() -> str:
    item = ddb.table(config.TABLE_MOCK()).get_item(Key={"PK": "CONFIG", "SK": "ACTIVE_RUN"}).get("Item")
    return (item or {}).get("runId", "DEMO")


def _scenario(run: str) -> str:
    item = ddb.table(config.TABLE_MOCK()).get_item(Key={"PK": f"RUN#{run}#SCENARIO", "SK": "ACTIVE"}).get("Item")
    return (item or {}).get("scenario", "happy")


def _start_execution(req: dict) -> str | None:
    try:
        resp = _sfn().start_execution(stateMachineArn=config.env("STATE_MACHINE_ARN"), name=req["requestId"],
                                      input=json.dumps({"requestId": req["requestId"],
                                                        "correlationId": req["correlationId"]}),
                                      traceHeader=os.environ.get("_X_AMZN_TRACE_ID", "")[:256] or None)
    except Exception as exc:  # noqa: BLE001
        code = getattr(exc, "response", {}).get("Error", {}).get("Code")
        if code == "ExecutionAlreadyExists":
            return f"{config.env('STATE_MACHINE_ARN').replace(':stateMachine:', ':execution:')}:{req['requestId']}"
        obs.error("start_execution_failed", errorCode=code)
        return None
    arn = resp["executionArn"]
    ddb.table(config.TABLE_TXN()).update_item(Key=domain.req_key(req["requestId"]),
                                              UpdateExpression="SET executionArn = :a",
                                              ExpressionAttributeValues={":a": arn})
    return arn


def _can_read(p: dict, req: dict) -> bool:
    if p["role"] in ("HelpDesk", "Administrator"):
        return True
    return p["role"] == "Student" and p.get("studentId") == req.get("studentId")


def create(event) -> dict:
    p = principal(event)
    require_role(p, "Student")
    student_id = p.get("studentId")
    if not student_id:
        raise ApiError("FORBIDDEN", "Cuenta sin estudiante asociado")
    body = body_json(event)
    term = str(body.get("term") or config.env("DEFAULT_TERM", "2027-I"))
    section_ids = body.get("sectionIds")
    if not isinstance(section_ids, list) or not 1 <= len(section_ids) <= MAX_SECTIONS:
        raise ApiError("BAD_REQUEST", f"sectionIds debe tener entre 1 y {MAX_SECTIONS} elementos")
    section_ids = sorted({str(s)[:16] for s in section_ids})
    key = headers(event).get("idempotency-key")
    payload = {"term": term, "sectionIds": section_ids}
    replay = idempotency.begin(p["sub"], "create-enrollment", key, payload)
    if replay is not None:
        obs.metric("duplicate_suppressed", outcome="replay", operation="create")
        return respond(202, replay)
    run = _active_run()
    cid = obs.context()["correlationId"]
    try:
        # Validación al iniciar (SPEC §4 I-01 regla 2); se repite antes de reservar.
        elig = aws_http.invoke("API_ACADEMICA_FN", "eligibility",
                               {"studentId": student_id, "sectionIds": section_ids, "term": term, "runId": run})
        if not elig.get("eligible"):
            idempotency.abort(p["sub"], "create-enrollment", key)
            timeline.record("aws.saga-start", "validate", "REJECTED", error_code="NOT_ELIGIBLE",
                            detail={"reasons": elig.get("reasons")})
            obs.metric("enrollment_requests", outcome="not_eligible")
            raise ApiError("BUSINESS_RULE", "La solicitud no cumple las reglas de matrícula",
                           details={"reasons": elig.get("reasons", [])})
        request_id = "REQ-" + time.strftime("%m%d", time.gmtime()) + "-" + secrets.token_hex(3).upper()
        now = ddb.now_iso()
        req = {"PK": f"REQ#{request_id}", "SK": "META", "entity": "REQUEST", "requestId": request_id,
               "studentId": student_id, "term": term, "sections": elig["sections"],
               "sectionIds": section_ids, "amount": int(elig["totalCents"]), "currency": "PEN",
               "status": "RECEIVED", "version": 1, "correlationId": cid, "runId": run,
               "createdAt": now, "updatedAt": now, "milestones": [domain.milestone("RECEIVED")],
               "GSI1PK": f"STU#{student_id}", "GSI1SK": now, "nonBlockingDebtCents": elig.get("nonBlockingDebtCents", 0)}
        env = events.envelope("EnrollmentRequested", "inicio-saga", request_id, 1,
                              {"studentId": student_id, "sectionIds": section_ids, "amountCents": req["amount"]})
        ddb.transact([ddb.put_tx(config.TABLE_TXN(), req, "attribute_not_exists(PK)"),
                      events.outbox_put(config.TABLE_TXN(), env)])
    except ApiError:
        raise
    except Exception:
        idempotency.abort(p["sub"], "create-enrollment", key)
        raise
    ddb.table(config.TABLE_TIMELINE()).put_item(Item={"PK": "RECENT", "SK": f"{now}#{cid}", "correlationId": cid,
                                                      "requestId": request_id, "studentId": student_id,
                                                      "expiresAt": ddb.epoch() + 3 * 86400})
    timeline.record("aws.saga-start", "POST /enrollments", "SUCCESS", detail={"requestId": request_id})
    _start_execution(req)
    result = {"requestId": request_id, "status": "RECEIVED", "statusUrl": f"/v1/enrollments/{request_id}",
              "correlationId": cid, "amountCents": req["amount"], "currency": "PEN"}
    idempotency.complete(p["sub"], "create-enrollment", key, result)
    obs.metric("enrollment_requests", outcome="accepted")
    return respond(202, result)


def get_one(event) -> dict:
    p = principal(event)
    request_id = event["pathParameters"]["id"]
    req = domain.load(request_id, consistent=False)
    if not req or not _can_read(p, req):
        raise ApiError("NOT_FOUND", "Solicitud no encontrada")  # 404: no revelar existencia (AC07)
    if req["status"] == "RECEIVED" and not req.get("executionArn"):
        _start_execution(req)  # recuperación idempotente de StartExecution fallido
    view = domain.public_view(req, include_admin=p["role"] == "Administrator")
    view["paymentCount"] = 1 if req.get("paymentId") else 0
    return respond(200, view)


def list_mine(event) -> dict:
    p = principal(event)
    qs = event.get("queryStringParameters") or {}
    if p["role"] == "Student":
        student_id = p.get("studentId")
    else:
        student_id = qs.get("studentId")
        if not student_id:
            raise ApiError("BAD_REQUEST", "studentId requerido")
    resp = ddb.table(config.TABLE_TXN()).query(IndexName="GSI1", KeyConditionExpression=Key("GSI1PK").eq(
        f"STU#{student_id}"), ScanIndexForward=False, Limit=20)
    items = [domain.public_view(ddb.from_ddb(i), include_admin=p["role"] == "Administrator")
             for i in resp.get("Items", [])]
    return respond(200, {"studentId": student_id, "items": items})


def pay(event) -> dict:
    p = principal(event)
    require_role(p, "Student")
    request_id = event["pathParameters"]["id"]
    body = body_json(event)
    key = headers(event).get("idempotency-key")
    req = domain.load(request_id)
    if not req or req.get("studentId") != p.get("studentId"):
        raise ApiError("NOT_FOUND", "Solicitud no encontrada")
    order_id = body.get("paymentOrderId")
    if order_id != req.get("orderId"):
        raise ApiError("CONFLICT", "La orden de pago no corresponde a la solicitud")
    replay = idempotency.begin(p["sub"], f"pay-{request_id}", key, {"paymentOrderId": order_id})
    if replay is not None:
        obs.metric("duplicate_suppressed", outcome="replay", operation="pay")
        timeline.record("aws.payments", "POST /pay (replay)", "SUCCESS", detail={"duplicate": True})
        return respond(202, replay)
    if req["status"] != "PAYMENT_PENDING":
        # Nunca un nuevo cargo: se informa el estado actual (PAID/PENDING_REGISTRATION/...)
        result = {"requestId": request_id, "status": req["status"], "paymentOrderId": order_id,
                  "message": domain.USER_MESSAGES.get(req["status"], "Pago ya procesado"), "newCharge": False}
        idempotency.complete(p["sub"], f"pay-{request_id}", key, result)
        obs.metric("duplicate_suppressed", outcome="state_guard", operation="pay")
        return respond(202, result)
    if req.get("reservationExpiresAt") and ddb.epoch() > int(req["reservationExpiresAt"]):
        idempotency.abort(p["sub"], f"pay-{request_id}", key)
        raise ApiError("BUSINESS_RULE", "La reserva expiró; inicie una nueva solicitud",
                       details={"reason": "RESERVATION_EXPIRED"})
    duplicate = _scenario(req.get("runId", "DEMO")) == "duplicate_webhook"
    try:
        order = aws_http.invoke("API_PAGOS_FN", "capture", {"paymentOrderId": order_id, "runId": req.get("runId"),
                                                            "duplicateWebhook": duplicate})
    except Exception:
        idempotency.abort(p["sub"], f"pay-{request_id}", key)
        raise
    timeline.record("aws.payments", "capture", "SUCCESS", detail={"orderStatus": order.get("status")})
    obs.metric("payment_captures", outcome="requested")
    result = {"requestId": request_id, "status": "PAYMENT_PENDING", "paymentOrderId": order_id,
              "providerStatus": order.get("status"),
              "message": "Pago enviado. Esperando confirmación del proveedor. No vuelva a pagar."}
    idempotency.complete(p["sub"], f"pay-{request_id}", key, result)
    return respond(202, result)


def schedule(event) -> dict:
    p = principal(event)
    require_role(p, "Student")
    sid = p["studentId"]
    resp = ddb.table(config.TABLE_TXN()).query(KeyConditionExpression=Key("PK").eq(f"STU#{sid}") &
                                               Key("SK").begins_with("ENR#"))
    enrolled = ddb.from_ddb(resp.get("Items", []))
    return respond(200, {"studentId": sid, "enrolled": enrolled})


@api_handler
def handler(event, context):
    route = (event["httpMethod"], event["resource"])
    if route == ("POST", "/v1/enrollments"):
        return create(event)
    if route == ("GET", "/v1/enrollments"):
        return list_mine(event)
    if route == ("GET", "/v1/enrollments/{id}"):
        return get_one(event)
    if route == ("POST", "/v1/enrollments/{id}/pay"):
        return pay(event)
    if route == ("GET", "/v1/me/schedule"):
        return schedule(event)
    raise ApiError("NOT_FOUND", "Ruta no existe")
