"""Observabilidad transversal: logs JSON, métricas EMF y contexto W3C.

SPEC §10: logs JSON con correlationId/traceId/spanId, métricas de negocio de baja
cardinalidad (sin requestId como dimensión) y propagación ``traceparent``.

- Las métricas se emiten con CloudWatch Embedded Metric Format (EMF): sin llamadas
  a la API de CloudWatch (costo 0 por PutMetricData; sólo ingestión de logs).
- X-Ray recibe los spans de forma nativa (``tracing_config { mode = "Active" }``
  en Lambda, Step Functions y API Gateway). El traceId W3C se deriva del header
  ``_X_AMZN_TRACE_ID`` cuando existe para enlazar ambas vistas.
"""
from __future__ import annotations

import contextvars
import json
import os
import secrets
import sys
import time
from typing import Any

SERVICE = os.environ.get("SERVICE_NAME", "nexo")
ENVIRONMENT = os.environ.get("ENVIRONMENT", "demo")
INITIATIVE = os.environ.get("INITIATIVE", "i01")
METRIC_NAMESPACE = os.environ.get("METRIC_NAMESPACE", "NexoGlobal/MVP")

_ctx: contextvars.ContextVar[dict | None] = contextvars.ContextVar("nexo_ctx", default=None)

# Claves que jamás se escriben en logs (SPEC §10: sin taskToken ni secretos)
_REDACT = {"taskToken", "token", "authorization", "Authorization", "password",
           "secret", "hmac", "signature", "privateKey", "id_token", "access_token"}


def new_trace_id() -> str:
    return secrets.token_hex(16)


def new_span_id() -> str:
    return secrets.token_hex(8)


def parse_traceparent(value: str | None) -> tuple[str, str] | None:
    if not value:
        return None
    parts = value.split("-")
    if len(parts) == 4 and len(parts[1]) == 32 and len(parts[2]) == 16:
        return parts[1], parts[2]
    return None


def xray_trace_id() -> str | None:
    """Convierte Root=1-5759e988-bd862e3fe1be46a994272793 a 32 hex (W3C)."""
    raw = os.environ.get("_X_AMZN_TRACE_ID", "")
    for part in raw.split(";"):
        if part.startswith("Root=1-"):
            return part[len("Root=1-"):].replace("-", "")
    return None


def bind(**fields: Any) -> None:
    """Agrega campos al contexto de logging de la invocación actual."""
    current = dict(_ctx.get() or {})
    current.update({k: v for k, v in fields.items() if v is not None})
    _ctx.set(current)


def reset(correlation_id: str | None = None, traceparent: str | None = None) -> dict:
    parsed = parse_traceparent(traceparent)
    trace_id = parsed[0] if parsed else (xray_trace_id() or new_trace_id())
    span_id = new_span_id()
    ctx = {"correlationId": correlation_id, "traceId": trace_id, "spanId": span_id,
           "parentSpanId": parsed[1] if parsed else None}
    _ctx.set({k: v for k, v in ctx.items() if v})
    return ctx


def context() -> dict:
    return dict(_ctx.get() or {})


def traceparent() -> str:
    c = (_ctx.get() or {})
    trace_id = c.get("traceId") or new_trace_id()
    span_id = c.get("spanId") or new_span_id()
    return f"00-{trace_id}-{span_id}-01"


def _scrub(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: ("***" if k in _REDACT else _scrub(v)) for k, v in value.items()}
    if isinstance(value, list):
        return [_scrub(v) for v in value]
    return value


def log(severity: str, message: str, **fields: Any) -> None:
    record = {
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime()) + "Z",
        "severity": severity,
        "message": message,
        "service.name": SERVICE,
        "environment": ENVIRONMENT,
        "initiative": INITIATIVE,
        **(_ctx.get() or {}),
        **_scrub(fields),
    }
    sys.stdout.write(json.dumps(record, default=str) + "\n")


def info(message: str, **fields: Any) -> None:
    log("INFO", message, **fields)


def warn(message: str, **fields: Any) -> None:
    log("WARNING", message, **fields)


def error(message: str, **fields: Any) -> None:
    log("ERROR", message, **fields)


def metric(name: str, value: float = 1, unit: str = "Count", outcome: str = "ok",
           **extra_dims: str) -> None:
    """Métrica EMF. Dimensiones: environment, initiative, outcome (+ extras acotadas)."""
    dims = {"environment": ENVIRONMENT, "initiative": INITIATIVE, "outcome": outcome, **extra_dims}
    doc = {
        "_aws": {
            "Timestamp": int(time.time() * 1000),
            "CloudWatchMetrics": [{
                "Namespace": METRIC_NAMESPACE,
                "Dimensions": [list(dims.keys())],
                "Metrics": [{"Name": name, "Unit": unit}],
            }],
        },
        name: value,
        **dims,
        "correlationId": (_ctx.get() or {}).get("correlationId"),  # propiedad, no dimensión
    }
    sys.stdout.write(json.dumps(doc) + "\n")


class Timer:
    def __enter__(self):
        self.start = time.perf_counter()
        return self

    def __exit__(self, *exc):
        self.ms = int((time.perf_counter() - self.start) * 1000)
        return False
