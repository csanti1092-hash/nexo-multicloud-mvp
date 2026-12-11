# 14 · Guion de demostración (5 minutos)

**Antes de cronometrar:** `make seed` (runId nuevo + jobs GCP), login en 4 pestañas (ana, tutor.lucia, auditor.elena, admin.ops), consolas abiertas (Step Functions, X-Ray, Cloud Trace, Firestore, Azure Storage), banner *AUTH mock* visible. En el panel Operaciones activar **"Timeout Core x2 tras pago"**.

| Tiempo | Acción | Qué se muestra |
|---|---|---|
| 00:00–00:15 | Diapositiva: 3 riesgos, 3 nubes con rol propio | AWS I-01, Azure Pagos/Atención, GCP I-02/I-03 |
| 00:15–02:00 | **ana**: oferta (asOf), seleccionar SEC-102 + SEC-106 (horario sin cruces; probar SEC-104 → cruce), *Validar y reservar* → `PAYMENT_PENDING` → *Pagar* → `PENDING_REGISTRATION` ("No vuelva a pagar") → *Repetir pago* (sin nuevo cobro) → `ENROLLED` | **admin.ops**: dashboard con nodos AWS/Azure/mock, 2 errores del Core (↻), recuperación, cobros efectivos = 1, evento a LMS y a GCP (Pub/Sub) |
| 02:00–03:10 | **tutor.lucia**: NX-001 → señales con fuente y frescura (LMS 9 días, deuda S/150, retiro abierto en Azure Atención), **ALTO 100** con factores; registrar intervención | Mismo `eventId` AWS→GCP (WIF), cuarentena del lead ambiguo, riesgo no cambia al intervenir |
| 03:10–04:00 | **auditor.elena**: expediente ASMT-101 (LMS, Proctoring, M365, Core, Atención/Azure), hash y generación → *Verificar* (VERIFIED) → *Copia alterada* (MISMATCH) → *Descargar* (URL 5 min) | Custodia inmutable, auditoría, retención sin lock |
| 04:00–04:35 | Dashboard: seleccionar el correlationId del fallo → pestaña Trazas (X-Ray, Cloud Trace, Step Functions) y Métricas (p50/p95 con n, colas/DLQ) | Telemetría real de ambos proveedores, desfase explicado |
| 04:35–05:00 | Terraform (stacks y Conftest), pestaña FinOps (estimado por nube, budgets, etiquetas), `evidence/acceptance-*.json` | IaC reproducible, costos, pruebas |

**Evidencia pre-ejecutada (no en vivo):** reversa (AC06), incierto → MANUAL_REVIEW (AC05), último cupo y deuda (AC25), relay caído (AC18), DLQ (AC19), acceso denegado (AC12/AC17/AC20).

**Contingencia:** si falla la red, usar la grabación del ensayo y declararlo; no presentar valores como medición en vivo.
