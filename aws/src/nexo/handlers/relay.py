"""Relay Outbox (PAT04 Transactional Outbox, PAT03 EDA).

DynamoDB Streams (filtro: INSERT de ítems entity=OUTBOX) -> EventBridge PutEvents.
Revisa el resultado por entrada y reporta sólo las fallidas (ReportBatchItemFailures
por SequenceNumber). La publicación puede duplicarse: todos los consumidores
deduplican por eventId.

AC18: el escenario ``relay_failure`` simula una caída del relay después del commit
(el primer intento de cada eventId falla); el reintento del stream recupera la
publicación. Runbook de reenvío si el stream (24 h) expira:
``POST /v1/demo/outbox/replay`` (operations.py).
"""
from __future__ import annotations

import json

from ..common import config, ddb, idempotency, obs, timeline

BUS = config.env("EVENT_BUS_NAME", "")


def _events():
    import boto3
    return boto3.client("events")


def _relay_failure_active() -> bool:
    try:
        item = ddb.table(config.TABLE_MOCK()).get_item(Key={"PK": "CONFIG", "SK": "ACTIVE_RUN"}).get("Item") or {}
        run = item.get("runId", "DEMO")
        sc = ddb.table(config.TABLE_MOCK()).get_item(Key={"PK": f"RUN#{run}#SCENARIO", "SK": "ACTIVE"}).get("Item")
        return (sc or {}).get("scenario") == "relay_failure"
    except Exception:  # noqa: BLE001
        return False


def publish(envelopes: list[dict]) -> list[bool]:
    entries = [{"EventBusName": BUS, "Source": f"nexo.{e['source']}", "DetailType": e["eventType"],
                "Detail": json.dumps(e)} for e in envelopes]
    resp = _events().put_events(Entries=entries)
    return ["ErrorCode" not in r for r in resp["Entries"]]


def handler(event, context):
    failures = []
    batch = []
    fail_inject = _relay_failure_active()
    for record in event.get("Records", []):
        img = record["dynamodb"].get("NewImage")
        if record.get("eventName") != "INSERT" or not img:
            continue
        item = ddb.deserialize_item(img)
        env = json.loads(item["envelope"])
        if fail_inject and idempotency.consumer_once("relay-failure-injection", env["eventId"]):
            obs.reset(env.get("correlationId"), env.get("traceparent"))
            timeline.record("aws.relay-outbox", "PutEvents", "ERROR", error_code="RELAY_FAILURE_INJECTED",
                            event_id=env["eventId"])
            failures.append({"itemIdentifier": record["dynamodb"]["SequenceNumber"]})
            continue
        batch.append((record["dynamodb"]["SequenceNumber"], item, env))
    for i in range(0, len(batch), 10):
        chunk = batch[i:i + 10]
        ok = publish([env for _, _, env in chunk])
        for (seq, item, env), success in zip(chunk, ok, strict=False):
            obs.reset(env.get("correlationId"), env.get("traceparent"))
            obs.bind(component="aws.relay-outbox", eventId=env["eventId"], eventType=env["eventType"])
            if success:
                ddb.table(config.TABLE_TXN()).update_item(Key={"PK": item["PK"], "SK": "EVT"},
                                                          UpdateExpression="SET publishedAt = :t",
                                                          ExpressionAttributeValues={":t": ddb.now_iso()})
                timeline.record("aws.eventbridge", f"PutEvents {env['eventType']}", "SUCCESS",
                                event_id=env["eventId"])
            else:
                failures.append({"itemIdentifier": seq})
    # Para streams, el primer fallo reportado reprocesa desde ahí (orden por shard)
    return {"batchItemFailures": failures[:1]}
