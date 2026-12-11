# 06 · Observabilidad multinube

## 1. Señales por proveedor

| Señal | AWS | GCP | Azure |
|---|---|---|---|
| Logs estructurados JSON | CloudWatch Logs (7 días) — `obs.log` con `service.name`, `correlationId`, `traceId`, `spanId`, `eventId`, `attempt`, `outcome` | Cloud Logging — `logging.googleapis.com/trace` + `componentId` | App Service logs + Application Insights |
| Trazas | **X-Ray nativo** activo en API Gateway, Lambda y Step Functions | **Cloud Trace** vía OpenTelemetry SDK (`CloudTraceSpanExporter`) + trazas de request de Cloud Run | Application Insights (azure-monitor-opentelemetry) |
| Métricas de negocio | CloudWatch **EMF** (sin `PutMetricData`): `enrollment_requests`, `enrollment_completed`, `payment_captures`, `duplicate_suppressed`, `registration_retries`, `registration_errors`, `logins`, `auth_rejected` | Logs con `metric=` (`student_profiles_updated`, `risk_evaluated`, `evidence_verified`, `evidence_mismatch`) para métricas basadas en logs | Requests/dependencias automáticas |
| Alarmas | DLQ > 0 (8 colas), SAGA fallida; SNS opcional por correo | DLT con suscripción de retención para inspección | — |
| Tablero nativo | `aws_cloudwatch_dashboard.ops` | Cloud Monitoring (explorador) | App Insights |

Dimensiones de métricas de **baja cardinalidad** (`environment`, `initiative`, `outcome`); `requestId`/`traceId` nunca son dimensión.

## 2. Correlación entre nubes

1. La SPA genera `X-Correlation-Id` por operación; el API lo valida o genera.
2. `traceparent` W3C viaja en HTTP saliente, en el envelope de eventos (EventBridge/SQS) y como atributo Pub/Sub.
3. El `eventId` es determinista por transición: el mismo valor en DynamoDB, EventBridge, SQS, Pub/Sub y Firestore (`processedEvents`).
4. La **Consulta Trazabilidad** (`operations.py`) une: timeline de DynamoDB (hitos AWS, incluidos los de mocks marcados `origin=mock`) + **Cloud Logging** consultado con la SA de sólo lectura vía WIF (`jsonPayload.correlationId`). Expone `telemetryAsOf` separado del estado de negocio persistido.

## 3. Cloud Operations Dashboard (SPEC §8)

- Carriles **AWS · Azure · GCP · mocks** con los nombres del Draw.io; nodos fuera del MVP marcados `⊘`.
- Estados con icono + texto + color; desconocido si no hay datos; el error histórico persiste tras la recuperación (`n err`).
- Aristas sólo entre componentes realmente observados en orden temporal; sin animaciones ficticias.
- Polling cada 2 s con backoff hasta 10 s; se detiene al finalizar o al salir de la vista.
- Pestañas: Métricas (p50/p95 **sólo con n ≥ 5**, colas y DLQ), Trazas (X-Ray, Cloud Trace, historial Step Functions), FinOps.

## 4. Lo que NO se afirma

- Que las trazas de X-Ray y Cloud Trace formen una única traza visual: se enlazan por `traceId`/`correlationId` y pueden aparecer separadas.
- Percentiles con muestras pequeñas.
- Latencias objetivo como SLA: los ≤ 5 s de hitos son objetivo de laboratorio de bajo volumen (medir en el ensayo).
