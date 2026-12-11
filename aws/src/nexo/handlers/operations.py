"""Consulta Trazabilidad / Cloud Operations Dashboard (SPEC §8, DS-07; AC21/AC22).

- ``GET /v1/operations`` -> operaciones recientes (correlationId)
- ``GET /v1/operations/{correlationId}`` -> estado de negocio + nodos/aristas
  observados + timeline + telemetría GCP (Cloud Logging vía WIF, SA de solo lectura)
- ``GET /v1/operations/summary`` -> métricas agregadas (p50/p95 con n, colas, DLQ)
- ``GET /v1/finops`` -> estimación, presupuestos y etiquetas (no equivale a factura)
- ``POST /v1/demo/scenarios|reset`` / ``GET /v1/demo/state`` -> panel de escenarios
- ``POST /v1/demo/outbox/replay`` -> runbook de reenvío de outbox pendiente

Nunca se consulta Cloud APIs desde el navegador; aquí se limita la ventana y se
cachea brevemente para controlar costos. No se simulan métricas: si no hay datos
el estado es ``UNKNOWN``.
"""
from __future__ import annotations

import json
import os
import statistics
import time
from pathlib import Path

from boto3.dynamodb.conditions import Key

from ..common import aws_http, config, ddb, gcp_wif
from ..common.http import ApiError, api_handler, body_json, call, principal, respond

_cache: dict[str, tuple[float, dict]] = {}
REGION = os.environ.get("AWS_REGION", "us-east-1")
FINOPS = Path(__file__).resolve().parent.parent / "fixtures" / "finops.json"


def _timeline(cid: str) -> list[dict]:
    resp = ddb.table(config.TABLE_TIMELINE()).query(KeyConditionExpression=Key("PK").eq(cid), Limit=400)
    return [{k: v for k, v in ddb.from_ddb(i).items() if k not in ("PK", "expiresAt")} for i in resp.get("Items", [])]


def _gcp_logs(cid: str) -> tuple[list[dict], str | None]:
    """Hitos GCP desde Cloud Logging por jsonPayload.correlationId (SA de solo lectura)."""
    sa, project = config.env("GCP_OBSERVABILITY_SA", ""), config.env("GCP_PROJECT_ID", "")
    if not (sa and project):
        return [], "gcp_not_configured"
    cached = _cache.get("logs:" + cid)
    if cached and time.time() - cached[0] < 4:
        return cached[1]["items"], None
    try:
        token = gcp_wif.sa_access_token(config.env("GCP_WIF_AUDIENCE"), sa)
        since = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 6 * 3600))
        flt = (f'resource.type=("cloud_run_revision" OR "cloud_run_job") AND jsonPayload.correlationId="{cid}" '
               f'AND jsonPayload.componentId:* AND timestamp>="{since}"')
        status, body = call("POST", "https://logging.googleapis.com/v2/entries:list",
                            {"resourceNames": [f"projects/{project}"], "filter": flt, "orderBy": "timestamp asc",
                             "pageSize": 100}, {"Authorization": f"Bearer {token}"}, timeout=6)
    except Exception as exc:  # noqa: BLE001
        return [], f"gcp_telemetry_error:{type(exc).__name__}"
    if status != 200:
        return [], f"gcp_logging_{status}"
    items = []
    for e in body.get("entries", []):
        jp = e.get("jsonPayload", {})
        items.append({"componentId": jp.get("componentId"), "operation": jp.get("operation") or jp.get("message"),
                      "state": jp.get("state", "SUCCESS"), "origin": "real", "observedAt": e.get("timestamp"),
                      "traceId": (e.get("trace") or "").split("/")[-1] or jp.get("traceId"),
                      "spanId": e.get("spanId"), "eventId": jp.get("eventId"), "attempt": jp.get("attempt"),
                      "errorCode": jp.get("errorCode"), "durationMs": jp.get("durationMs"),
                      "source": "cloud-logging"})
    _cache["logs:" + cid] = (time.time(), {"items": items})
    return items, None


def _find_request(cid: str, timeline: list[dict]) -> dict | None:
    for t in timeline:
        rid = (t.get("detail") or {}).get("requestId")
        if rid:
            item = ddb.table(config.TABLE_TXN()).get_item(Key={"PK": f"REQ#{rid}", "SK": "META"}).get("Item")
            return ddb.from_ddb(item) if item else None
    return None


def _xray_id(trace_id: str | None) -> str | None:
    if trace_id and len(trace_id) == 32:
        return f"1-{trace_id[:8]}-{trace_id[8:]}"
    return None


def operation(cid: str, role: str) -> dict:
    aws_items = _timeline(cid)
    gcp_items, gcp_status = _gcp_logs(cid)
    items = sorted(aws_items + gcp_items, key=lambda x: x.get("observedAt") or "")
    nodes: dict[str, dict] = {}
    for it in items:
        comp = it.get("componentId")
        if not comp:
            continue
        n = nodes.setdefault(comp, {"componentId": comp, "attempts": 0, "errors": 0, "origin": it.get("origin")})
        n["state"] = it.get("state")
        n["lastObservedAt"] = it.get("observedAt")
        n["attempts"] = max(n["attempts"], int(it.get("attempt") or 0))
        if it.get("state") in ("ERROR", "RETRYING"):
            n["errors"] += 1
            n["hadError"] = True
    # Aristas: transición entre componentes consecutivos realmente observados
    edges, prev = [], None
    for it in items:
        comp = it.get("componentId")
        if comp and prev and comp != prev:
            edge = {"from": prev, "to": comp}
            if edge not in edges:
                edges.append(edge)
        prev = comp or prev
    req = _find_request(cid, aws_items)
    trace_ids = sorted({i["traceId"] for i in items if i.get("traceId")})
    result = {
        "correlationId": cid,
        "status": req.get("status") if req else "UNKNOWN",
        "requestId": req.get("requestId") if req else None,
        "updatedAt": req.get("updatedAt") if req else None,
        "telemetryAsOf": items[-1]["observedAt"] if items else None,
        "gcpTelemetry": gcp_status or "ok",
        "nodes": list(nodes.values()), "edges": edges, "timeline": items,
        "traces": {
            "xray": [{"traceId": _xray_id(t), "url": f"https://{REGION}.console.aws.amazon.com/cloudwatch/home?region="
                      f"{REGION}#xray:traces/{_xray_id(t)}"} for t in trace_ids if _xray_id(t)][:5],
            "cloudTrace": [{"traceId": t, "url": f"https://console.cloud.google.com/traces/list?project="
                            f"{config.env('GCP_PROJECT_ID', '')}&tid={t}"} for t in trace_ids][:5],
            "stepFunctions": ({"executionArn": req.get("executionArn"),
                               "url": f"https://{REGION}.console.aws.amazon.com/states/home?region={REGION}"
                                      f"#/v2/executions/details/{req.get('executionArn')}"}
                              if req and req.get("executionArn") and role == "Administrator" else None),
        },
        "generatedAt": ddb.now_iso(),
    }
    if req:
        result["business"] = {k: req.get(k) for k in ("requestId", "status", "amount", "currency", "sectionIds",
                                                      "reason", "milestones", "studentId")}
        result["business"]["paymentCount"] = 1 if req.get("paymentId") else 0
    return result


def recent() -> dict:
    resp = ddb.table(config.TABLE_TIMELINE()).query(KeyConditionExpression=Key("PK").eq("RECENT"),
                                                    ScanIndexForward=False, Limit=15)
    return {"items": [{k: v for k, v in ddb.from_ddb(i).items() if k in ("correlationId", "requestId", "studentId", "SK")}
                      for i in resp.get("Items", [])]}


def _queue_depths() -> list[dict]:
    import boto3
    sqs = boto3.client("sqs")
    out = []
    for name, url in json.loads(config.env("QUEUE_URLS_JSON", "{}")).items():
        try:
            attrs = sqs.get_queue_attributes(QueueUrl=url, AttributeNames=[
                "ApproximateNumberOfMessages", "ApproximateNumberOfMessagesNotVisible"])["Attributes"]
            out.append({"queue": name, "visible": int(attrs["ApproximateNumberOfMessages"]),
                        "inFlight": int(attrs["ApproximateNumberOfMessagesNotVisible"]), "isDlq": name.endswith("-dlq")})
        except Exception as exc:  # noqa: BLE001
            out.append({"queue": name, "state": "UNKNOWN", "error": type(exc).__name__})
    return out


def summary() -> dict:
    cached = _cache.get("summary")
    if cached and time.time() - cached[0] < 10:
        return cached[1]
    recent_ops = recent()["items"]
    durations: dict[str, list[int]] = {}
    counts: dict[str, int] = {}
    for op in recent_ops:
        for it in _timeline(op["correlationId"]):
            comp = it.get("componentId", "?")
            if it.get("durationMs") is not None:
                durations.setdefault(comp, []).append(int(it["durationMs"]))
            key = f"{comp}:{it.get('state')}"
            counts[key] = counts.get(key, 0) + 1
    latency = []
    for comp, vals in sorted(durations.items()):
        entry = {"componentId": comp, "n": len(vals)}
        if len(vals) >= 5:  # no inventar percentiles con muestras insuficientes
            q = statistics.quantiles(vals, n=20)
            entry.update(p50=int(statistics.median(vals)), p95=int(q[18]))
        else:
            entry["note"] = "muestra insuficiente (<5)"
        latency.append(entry)
    out = {"window": "últimas 15 operaciones", "latency": latency, "events": counts,
           "queues": _queue_depths(), "generatedAt": ddb.now_iso()}
    _cache["summary"] = (time.time(), out)
    return out


def finops() -> dict:
    data = json.loads(FINOPS.read_text(encoding="utf-8"))
    budgets = []
    try:
        import boto3
        acct = boto3.client("sts").get_caller_identity()["Account"]
        for b in boto3.client("budgets").describe_budgets(AccountId=acct).get("Budgets", []):
            if b["BudgetName"].startswith(config.env("NAME_PREFIX", "nexo")):
                spend = b.get("CalculatedSpend", {})
                budgets.append({"cloud": "aws", "name": b["BudgetName"], "limitUsd": b["BudgetLimit"]["Amount"],
                                "actualUsd": spend.get("ActualSpend", {}).get("Amount"),
                                "forecastUsd": spend.get("ForecastedSpend", {}).get("Amount"),
                                "source": "AWS Budgets (latencia de facturación ~24 h)"})
    except Exception as exc:  # noqa: BLE001
        budgets.append({"cloud": "aws", "state": "UNKNOWN", "error": type(exc).__name__})
    data["budgets"] = budgets
    data["budgetStatus"] = json.loads(config.env("BUDGET_STATUS_JSON", "{}"))
    data["note"] = "Estimación ≠ factura. El consumo facturado aparece con retraso y se muestra con su fecha."
    return data


def _mocks_admin(method: str, path: str, body: dict | None = None):
    """Vía API Académica (IAM) -> /mock/admin (SigV4). Evita dependencia circular API<->Lambda."""
    return aws_http.invoke("API_ACADEMICA_FN", "admin", {"method": method, "path": path, "body": body})


def replay_outbox() -> dict:
    """Runbook: re-publica outbox sin publishedAt (stream expirado o relay caído)."""
    from .relay import publish
    tbl = ddb.table(config.TABLE_TXN())
    resp = tbl.scan(FilterExpression="entity = :o AND attribute_not_exists(publishedAt)",
                    ExpressionAttributeValues={":o": "OUTBOX"}, Limit=200)
    pending = [ddb.from_ddb(i) for i in resp.get("Items", [])]
    envs = [json.loads(i["envelope"]) for i in pending][:50]
    ok = publish(envs) if envs else []
    for item, success in zip(pending, ok, strict=False):
        if success:
            tbl.update_item(Key={"PK": item["PK"], "SK": "EVT"}, UpdateExpression="SET publishedAt = :t",
                            ExpressionAttributeValues={":t": ddb.now_iso()})
    return {"pending": len(pending), "republished": sum(ok)}


@api_handler
def handler(event, context):
    p = principal(event)
    method, resource = event["httpMethod"], event["resource"]
    if resource == "/v1/operations/{correlationId}":
        cid = event["pathParameters"]["correlationId"]
        data = operation(cid, p["role"])
        if p["role"] == "HelpDesk":  # mesa de ayuda: estado y timeline, sin enlaces técnicos
            data.pop("traces", None)
        return respond(200, data)
    if resource == "/v1/operations":
        return respond(200, recent())
    if resource == "/v1/operations/summary":
        return respond(200, summary())
    if resource == "/v1/finops":
        return respond(200, finops())
    if resource == "/v1/demo/scenarios" and method == "POST":
        return respond(202, _mocks_admin("POST", "scenario", {"scenario": body_json(event).get("scenario")}))
    if resource == "/v1/demo/reset" and method == "POST":
        return respond(202, _mocks_admin("POST", "reset", {}))
    if resource == "/v1/demo/state":
        return respond(200, _mocks_admin("GET", "state"))
    if resource == "/v1/demo/outbox/replay" and method == "POST":
        return respond(202, replay_outbox())
    raise ApiError("NOT_FOUND", "Ruta no existe")
