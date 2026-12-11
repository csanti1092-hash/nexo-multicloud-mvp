"""Oferta Académica (F01, PAT01 CQRS, PAT13 Materialized View).

Lee exclusivamente la Vista Oferta (DynamoDB). Nunca consulta al Core: si el Core
está caído (escenario ``core_down``) la consulta sigue respondiendo 200 con
``asOf`` (AC01). Los cupos son referenciales y eventualmente consistentes.
"""
from __future__ import annotations

from boto3.dynamodb.conditions import Key

from ..common import config, ddb, obs, timeline
from ..common.http import ApiError, api_handler, principal, respond


@api_handler
def handler(event, context):
    principal(event)
    term = (event.get("queryStringParameters") or {}).get("term") or config.env("DEFAULT_TERM", "2027-I")
    if len(term) > 16:
        raise ApiError("BAD_REQUEST", "term inválido")
    with obs.Timer() as t:
        resp = ddb.table(config.TABLE_OFFER()).query(KeyConditionExpression=Key("term").eq(term))
    items = ddb.from_ddb(resp.get("Items", []))
    as_of = max((i.get("asOf", "") for i in items), default=None)
    timeline.record("aws.offer", "GET /offer", "SUCCESS", duration_ms=t.ms, source="span")
    obs.metric("offer_queries")
    return respond(200, {"term": term, "asOf": as_of, "consistency": "eventual",
                         "note": "Cupos referenciales; la reserva valida contra el Core.",
                         "sections": sorted(items, key=lambda s: s["sectionId"])})
