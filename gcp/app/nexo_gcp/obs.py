"""Logs estructurados para Cloud Logging + spans OpenTelemetry -> Cloud Trace.

- Cada línea JSON incluye ``logging.googleapis.com/trace`` y ``spanId`` para que
  Cloud Logging la enlace con Cloud Trace, y ``componentId``/``correlationId``
  para que la Consulta Trazabilidad (AWS) la recupere vía WIF (DS-07).
- OpenTelemetry es opcional en tiempo de ejecución: si las librerías no están,
  el servicio funciona y sólo se pierde la exportación de spans manuales.
"""
from __future__ import annotations

import contextlib
import contextvars
import json
import os
import secrets
import sys
import time
from typing import Any

PROJECT = os.environ.get("GOOGLE_CLOUD_PROJECT", os.environ.get("GCP_PROJECT_ID", ""))
SERVICE = os.environ.get("SERVICE", "nexo-gcp")
ENVIRONMENT = os.environ.get("ENVIRONMENT", "demo")
_ctx: contextvars.ContextVar[dict | None] = contextvars.ContextVar("ctx", default=None)
_tracer = None


def init_tracing() -> None:
    global _tracer
    if os.environ.get("OTEL_ENABLED", "true").lower() != "true":
        return
    try:
        from opentelemetry import trace
        from opentelemetry.exporter.cloud_trace import CloudTraceSpanExporter
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor

        provider = TracerProvider(resource=Resource.create({"service.name": SERVICE,
                                                            "deployment.environment": ENVIRONMENT}))
        provider.add_span_processor(BatchSpanProcessor(CloudTraceSpanExporter(project_id=PROJECT or None)))
        trace.set_tracer_provider(provider)
        _tracer = trace.get_tracer("nexo")
    except Exception as exc:  # noqa: BLE001
        log("WARNING", "otel_disabled", reason=type(exc).__name__)


def flush() -> None:
    try:
        from opentelemetry import trace
        trace.get_tracer_provider().force_flush(5000)  # type: ignore[attr-defined]
    except Exception as exc:  # noqa: BLE001
        sys.stderr.write(f"otel_flush_failed {type(exc).__name__}\n")


def parse_traceparent(value: str | None) -> tuple[str, str] | None:
    if value:
        parts = value.split("-")
        if len(parts) == 4 and len(parts[1]) == 32:
            return parts[1], parts[2]
    return None


def reset(correlation_id: str | None, traceparent: str | None = None, cloud_trace: str | None = None) -> None:
    parsed = parse_traceparent(traceparent)
    trace_id = parsed[0] if parsed else None
    if not trace_id and cloud_trace:  # X-Cloud-Trace-Context: TRACE/SPAN;o=1
        trace_id = cloud_trace.split("/")[0]
    _ctx.set({"correlationId": correlation_id, "traceId": trace_id or secrets.token_hex(16),
              "spanId": secrets.token_hex(8), "parentSpanId": parsed[1] if parsed else None})


def bind(**fields: Any) -> None:
    c = dict(_ctx.get() or {})
    c.update({k: v for k, v in fields.items() if v is not None})
    _ctx.set(c)


def context() -> dict:
    return dict(_ctx.get() or {})


def traceparent() -> str:
    c = (_ctx.get() or {})
    return f"00-{c.get('traceId', secrets.token_hex(16))}-{c.get('spanId', secrets.token_hex(8))}-01"


def log(severity: str, message: str, **fields: Any) -> None:
    c = (_ctx.get() or {})
    rec = {"severity": severity, "message": message, "service.name": SERVICE, "environment": ENVIRONMENT,
           "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), **c, **fields}
    if c.get("traceId") and PROJECT:
        rec["logging.googleapis.com/trace"] = f"projects/{PROJECT}/traces/{c['traceId']}"
        rec["logging.googleapis.com/spanId"] = c.get("spanId")
    sys.stdout.write(json.dumps(rec, default=str) + "\n")
    sys.stdout.flush()


def milestone(component_id: str, operation: str, state: str = "SUCCESS", **fields: Any) -> None:
    """Hito consultable por el dashboard (filtro jsonPayload.componentId)."""
    log("ERROR" if state == "ERROR" else "INFO", operation, componentId=component_id, operation=operation,
        state=state, **fields)


@contextlib.contextmanager
def span(name: str, **attrs: Any):
    start = time.perf_counter()
    if _tracer is None:
        yield None
        return
    from opentelemetry import trace
    from opentelemetry.trace import NonRecordingSpan, SpanContext, TraceFlags
    c = (_ctx.get() or {})
    parent = None
    if c.get("traceId") and c.get("parentSpanId"):
        parent = trace.set_span_in_context(NonRecordingSpan(SpanContext(
            trace_id=int(c["traceId"], 16), span_id=int(c["parentSpanId"], 16), is_remote=True,
            trace_flags=TraceFlags(0x01))))
    with _tracer.start_as_current_span(name, context=parent) as s:
        for k, v in attrs.items():
            if v is not None:
                s.set_attribute(k, str(v))
        if c.get("correlationId"):
            s.set_attribute("correlationId", c["correlationId"])
        sc = s.get_span_context()
        bind(traceId=format(sc.trace_id, "032x"), spanId=format(sc.span_id, "016x"))
        try:
            yield s
        finally:
            s.set_attribute("durationMs", int((time.perf_counter() - start) * 1000))
