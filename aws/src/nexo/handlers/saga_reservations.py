"""Gestión Reservas (tareas SAGA, F02; PAT02, PAT09).

Acciones invocadas por Step Functions:
- ``validate_reserve``: revalida (prerrequisitos, cruces, deuda) y reserva atómica.
- ``release``: compensación, libera la reserva (idempotente).
- ``expire``: timeout de pago; libera sólo si la solicitud sigue sin pagar
  (comprobación explícita, no se confía en TTL de DynamoDB).
"""
from __future__ import annotations

from ..common import aws_http, config, domain, obs, timeline
from ..common.http import BusinessError

TTL = config.env_int("RESERVATION_TTL_SECONDS", 120)


def _reject(req: dict, reason: str, detail: dict | None = None) -> dict:
    domain.transition(req, "REJECTED", updates={"reason": reason}, note=reason,
                      emit=[("EnrollmentRejected", {"studentId": req["studentId"], "reason": reason,
                                                    **(detail or {})})], source="gestion-reservas")
    obs.metric("enrollment_completed", outcome="rejected")
    return {"outcome": "REJECTED", "reason": reason}


def validate_reserve(req: dict) -> dict:
    run = req.get("runId")
    if req["status"] in ("RESERVED", "PAYMENT_PENDING", "PAID", "PENDING_REGISTRATION", "ENROLLED"):
        return {"outcome": "RESERVED", "reservationId": req.get("reservationId")}  # reintento
    if req["status"] == "RECEIVED":
        elig = aws_http.invoke("API_ACADEMICA_FN", "eligibility", {
            "studentId": req["studentId"], "sectionIds": req["sectionIds"], "term": req["term"], "runId": run})
        if not elig.get("eligible"):
            timeline.record("aws.reservations", "validate", "REJECTED", error_code="NOT_ELIGIBLE")
            return _reject(req, "NOT_ELIGIBLE", {"reasons": elig.get("reasons", [])})
        req = domain.transition(req, "VALIDATED", source="gestion-reservas")
    reservation_id = "RES-" + req["requestId"]
    try:
        res = aws_http.invoke("API_ACADEMICA_FN", "reserve", {
            "reservationId": reservation_id, "studentId": req["studentId"], "sectionIds": req["sectionIds"],
            "ttlSeconds": TTL, "runId": run})
    except BusinessError as err:
        timeline.record("aws.reservations", "reserve", "REJECTED", error_code=err.code)
        return _reject(req, err.code)
    seats = res.get("sections") or []
    domain.transition(req, "RESERVED", updates={"reservationId": reservation_id,
                                                "reservationExpiresAt": int(res.get("expiresAt", 0))},
                      domain=("RESERVATION", {"reservationId": reservation_id, "sections": seats}),
                      emit=[("ReservationCreated", {"reservationId": reservation_id, "sections": seats})],
                      source="gestion-reservas")
    timeline.record("aws.reservations", "reserve", "SUCCESS", detail={"reservationId": reservation_id})
    return {"outcome": "RESERVED", "reservationId": reservation_id}


def release(req: dict, reason: str) -> dict:
    if not req.get("reservationId"):
        return {"released": False}
    res = aws_http.invoke("API_ACADEMICA_FN", "release", {"reservationId": req["reservationId"],
                                                          "runId": req.get("runId")})
    seats = res.get("sections") or []
    # Evento de liberación con cupo absoluto/versión para la vista CQRS
    from ..common import ddb, events
    env = events.envelope("ReservationReleased", "gestion-reservas", req["requestId"], int(req["version"]),
                          {"reservationId": req["reservationId"], "reason": reason, "sections": seats},
                          correlation_id=req.get("correlationId"),
                          event_id=f"evt-ReservationReleased-{req['reservationId']}")
    try:
        ddb.transact([events.outbox_put(config.TABLE_TXN(), env)])
    except Exception as exc:  # noqa: BLE001
        if not ddb.is_conditional_failure(exc):
            raise
    timeline.record("aws.reservations", "release", "COMPENSATED", detail={"reason": reason})
    return {"released": True}


def expire(req: dict) -> dict:
    current = domain.load(req["requestId"])
    if current["status"] != "PAYMENT_PENDING":
        return {"outcome": "ALREADY_" + current["status"]}
    order = aws_http.invoke("API_PAGOS_FN", "get_order", {"paymentOrderId": current["orderId"],
                                                          "runId": current.get("runId")})
    if order.get("status") == "CAPTURED":
        # Pago capturado pero webhook aún no procesado: no liberar a ciegas
        return {"outcome": "PAYMENT_IN_FLIGHT"}
    release(current, "RESERVATION_EXPIRED")
    return _reject(current, "RESERVATION_EXPIRED")


def handler(event, context):
    obs.reset(event.get("correlationId"))
    obs.bind(component="aws.reservations", requestId=event["requestId"])
    req = domain.load(event["requestId"])
    action = event["action"]
    if action == "validate_reserve":
        return validate_reserve(req)
    if action == "release":
        reason = event.get("reason", "COMPENSATION")
        out = release(req, reason)
        if reason == "SAGA_ERROR_BEFORE_PAYMENT" and req["status"] in ("RECEIVED", "VALIDATED", "RESERVED"):
            _reject(domain.load(req["requestId"]), "SYSTEM_ERROR_BEFORE_PAYMENT")
        return out
    if action == "expire":
        return expire(req)
    raise ValueError(action)
