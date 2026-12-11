"""Modelo de la solicitud de matrícula y transiciones condicionadas (SPEC §4 I-01 regla 5).

Tabla ``txn`` (single-table, stream NEW_IMAGE filtrado a entity=OUTBOX):

=====================  ==========  =============================================
PK                     SK          Contenido
=====================  ==========  =============================================
REQ#<requestId>        META        solicitud (status, version, sections, ...)
REQ#<requestId>        RESERVATION Estado Reservas
REQ#<requestId>        PAYMENT     Estado Pagos
REQ#<requestId>        REGISTRATION Estado Matrícula
STU#<studentId>        ENR#<term>#<sectionId>  matrícula oficial confirmada (horario)
OUTBOX#<eventId>       EVT         envelope del evento de dominio (PAT04)
=====================  ==========  =============================================
GSI1: GSI1PK=STU#<studentId>, GSI1SK=<createdAt> (solicitudes por alumno).
"""
from __future__ import annotations

from . import config, ddb, events, obs

STATUSES = ("RECEIVED", "VALIDATED", "RESERVED", "PAYMENT_PENDING", "PAID",
            "PENDING_REGISTRATION", "ENROLLED", "COMPENSATING", "REFUNDED",
            "REJECTED", "MANUAL_REVIEW")
TERMINAL = {"ENROLLED", "REFUNDED", "REJECTED", "MANUAL_REVIEW"}

ALLOWED = {
    "RECEIVED": {"VALIDATED", "REJECTED"},
    "VALIDATED": {"RESERVED", "REJECTED"},
    "RESERVED": {"PAYMENT_PENDING", "REJECTED"},
    "PAYMENT_PENDING": {"PAID", "REJECTED"},
    "PAID": {"PENDING_REGISTRATION", "MANUAL_REVIEW"},
    "PENDING_REGISTRATION": {"ENROLLED", "COMPENSATING", "MANUAL_REVIEW"},
    "COMPENSATING": {"REFUNDED", "MANUAL_REVIEW"},
    "ENROLLED": set(), "REFUNDED": set(), "REJECTED": set(), "MANUAL_REVIEW": set(),
}

USER_MESSAGES = {
    "PAID": "Pago confirmado. Matrícula en procesamiento. No vuelva a pagar.",
    "PENDING_REGISTRATION": "Pago confirmado. Matrícula en procesamiento. No vuelva a pagar.",
    "ENROLLED": "Matrícula confirmada.",
    "REFUNDED": "No fue posible registrar la matrícula. El pago fue revertido.",
    "MANUAL_REVIEW": "Su solicitud está en revisión. No vuelva a pagar; mesa de ayuda le contactará.",
    "REJECTED": "Solicitud rechazada.",
}


class TransitionConflict(Exception):
    def __init__(self, current: dict):
        super().__init__(f"status={current.get('status')} version={current.get('version')}")
        self.current = current


def can_transition(src: str, dst: str) -> bool:
    return dst in ALLOWED.get(src, set())


def req_key(request_id: str) -> dict:
    return {"PK": f"REQ#{request_id}", "SK": "META"}


def load(request_id: str, consistent: bool = True) -> dict | None:
    item = ddb.table(config.TABLE_TXN()).get_item(Key=req_key(request_id), ConsistentRead=consistent).get("Item")
    return ddb.from_ddb(item) if item else None


def milestone(status: str, note: str | None = None) -> dict:
    return {"status": status, "at": ddb.now_iso(), **({"note": note} if note else {})}


def transition(request: dict, dst: str, *, updates: dict | None = None,
               domain: tuple[str, dict] | None = None, emit: list[tuple[str, dict]] | None = None,
               extra_tx: list[dict] | None = None, source: str = "gestion-matricula",
               note: str | None = None) -> dict:
    """Transición atómica: META (condición status+version) + dominio + outbox.

    ``emit`` = [(eventType, data)]; el eventId se deriva de (tipo, aggregate, versión)
    y por eso un reintento produce el mismo eventId (dedupe aguas abajo).
    Devuelve la solicitud actualizada. Lanza ``TransitionConflict`` si el estado
    cambió (p.ej. callback tardío sobre ENROLLED).
    """
    src, version = request["status"], int(request["version"])
    if src == dst:
        return request
    if not can_transition(src, dst):
        raise TransitionConflict(request)
    new_version = version + 1
    tname = config.TABLE_TXN()
    ups = dict(updates or {})
    ups.update({"status": dst, "version": new_version, "updatedAt": ddb.now_iso()})
    names, values, sets = {}, {":from": src, ":v": version, ":m": [milestone(dst, note)]}, []
    for i, (k, v) in enumerate(ups.items()):
        names[f"#a{i}"] = k
        values[f":a{i}"] = v
        sets.append(f"#a{i} = :a{i}")
    names.update({"#status": "status", "#version": "version", "#ms": "milestones"})
    update = "SET " + ", ".join(sets) + ", #ms = list_append(if_not_exists(#ms, :empty), :m)"
    values[":empty"] = []
    tx = [ddb.update_tx(tname, req_key(request["requestId"]), update,
                        "#status = :from AND #version = :v", names, values)]
    if domain:
        dname, dattrs = domain
        tx.append(ddb.put_tx(tname, {"PK": f"REQ#{request['requestId']}", "SK": dname,
                                     "entity": "DOMAIN", "status": dst, "version": new_version,
                                     "updatedAt": ddb.now_iso(), **dattrs}))
    for event_type, data in emit or []:
        env = events.envelope(event_type, source, request["requestId"], new_version, data,
                              correlation_id=request.get("correlationId"))
        tx.append(events.outbox_put(tname, env))
    tx.extend(extra_tx or [])
    try:
        ddb.transact(tx)
    except Exception as exc:  # noqa: BLE001
        if ddb.is_conditional_failure(exc):
            current = load(request["requestId"]) or {}
            if current.get("status") == dst:
                return current  # reintento idempotente: ya se aplicó
            raise TransitionConflict(current) from exc
        raise
    obs.info("status_transition", requestId=request["requestId"], fromStatus=src, toStatus=dst,
             version=new_version)
    merged = dict(request)
    merged.update(ups)
    merged["milestones"] = list(request.get("milestones", [])) + [milestone(dst, note)]
    return merged


def public_view(req: dict, include_admin: bool = False) -> dict:
    view = {k: req.get(k) for k in ("requestId", "status", "term", "sections", "amount", "currency",
                                    "orderId", "reservationId", "registerId", "correlationId",
                                    "createdAt", "updatedAt", "milestones", "reason", "studentId",
                                    "reservationExpiresAt")}
    view["message"] = USER_MESSAGES.get(req.get("status"))
    if include_admin:
        view["executionArn"] = req.get("executionArn")
        view["runId"] = req.get("runId")
    return {k: v for k, v in view.items() if v is not None}
