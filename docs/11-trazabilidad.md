# 11 · Trazabilidad requerimiento → componente → código → prueba

## 1. Funcionalidades

| ID | Componentes (Draw.io) | Código | IaC | Aceptación |
|---|---|---|---|---|
| F01 | Oferta Académica, Vista Oferta (DynamoDB) | `aws/src/nexo/handlers/offer.py` | `aws/data.tf` (offer-view), `api.tf` | AC01 |
| F02 | Inicio SAGA, Step Functions, Gestión Reservas/Pagos/Matrícula, API Académica/Pagos, Core mock, Azure Pagos | `enrollments.py`, `saga_*.py`, `api_academica.py`, `api_pagos.py`, `mocks.py`, `azure/payments_app/app.py`, `statemachine/enrollment_saga.asl.json` | `aws/lambdas.tf`, `orchestration.tf`, `azure/main.tf` | AC02, AC03, AC25 |
| F03 | Panel demo, Core mock, SQS Registro | `operations.py` (`/demo/scenarios`), `mocks.py` (`transient`, `lost_response`, `uncertain`) | `data.tf` (queue registration) | AC04 |
| F04 | Procesador Registro, SQS Resultado, SAGA, Azure | `registration_processor.py`, `saga_registration.py`, `saga_payments.py` (`refund`, `reconcile`) | `lambdas.tf` (ESM `maximum_concurrency`) | AC04–AC06 |
| F05 | Consulta SAGA, Trazabilidad, EventBridge, SQS LMS | `enrollments.py` (GET), `consumers.py` (trace, lms), `relay.py` | `orchestration.tf` (reglas) | AC07, AC08 |
| F06 | Relay, EventBridge, SQS GCP, Publicador GCP (WIF), Pub/Sub, Job Ingesta, Identidad y Calidad | `gcp_publisher.py`, `common/gcp_wif.py`, `gcp/app/nexo_gcp/jobs.py`, `services.py` (`/push/e360`) | `gcp-base/main.tf` (WIF, topics), `gcp-run/main.tf` | AC09, AC10 |
| F07 | API Estudiante 360, Firestore | `services.py` (`GET /students`), `gcp_integration.py` | `gcp-run` | AC10 |
| F08 | Motor de Riesgo, Cloud Scheduler | `domain.evaluate_risk`, `services.py` (`/evaluate*`) | `gcp-run` (scheduler risk) | AC11 |
| F09 | API Estudiante 360 | `services.py` (interventions) | — | AC12 |
| F10 | Job Recolección, Storage temporal, Pub/Sub Evidencias, Validación y Custodia, Storage custodia | `jobs.py collect_evidence`, `services.py custody_object` | `gcp-base` (buckets), `gcp-run` | AC13, AC14 |
| F11 | API Evidencias, Integración GCP (WIF), catálogo, auditoría | `services.py` (`/evidence*`), `gcp_integration.py` | `gcp-run` (invoker) | AC15–AC17 |
| V4 login | IdP mock | `idp.py`, `authorizer.py`, `frontend/js/auth.js` | `aws/main.tf` (tls/secret) | AC20 |
| V4 multi-curso / un cobro | Core mock + Azure | `mocks.eligibility/reserve`, `enrollments.create` | — | AC02 |
| V4 horario con cruces | Core mock + SPA | `mocks.schedule_conflicts`, `frontend/js/util.js scheduleGrid` | — | unit `test_eligibility_rules` |
| V4 Mesa de Ayuda / Operaciones | SPA | `frontend/js/views/helpdesk.js`, `ops.js` | — | ensayo |

## 2. Patrones

| PAT | Implementación concreta | Evidencia |
|---|---|---|
| PAT01 CQRS | Tabla `offer-view` separada; `consumers.project` con cupo absoluto por versión | AC01, AC08 |
| PAT02 Saga Orchestration | `enrollment_saga.asl.json` (Standard, `waitForTaskToken`, Catch/Retry, compensación) | AC02, AC04–AC06 |
| PAT03 EDA | Streams → Relay → EventBridge → SQS → Publicador → Pub/Sub → Cloud Run | AC08, AC09 |
| PAT04 Transactional Outbox | `domain.transition` (TransactWriteItems estado+outbox), filtro `entity=OUTBOX`, `replay_outbox` | AC18, `test_transition_writes_state_and_outbox_atomically` |
| PAT05 Publish/Subscribe | 5 reglas EventBridge; 2 temas Pub/Sub | AC08, AC09 |
| PAT06 Queue-Based Load Leveling | SQS Registro con `maximum_concurrency=2` | AC19 |
| PAT07 Retry | Backoff 2/4/8/16/30 s + jitter; Retry de Step Functions; sin reintentar `BusinessError` | AC04 |
| PAT08 Idempotent Consumer | `idempotency.begin/consumer_once/dedupe_tx`, `processedEvents` Firestore, ETag Azure | AC03, AC09, AC14 |
| PAT09 Compensating Transaction | `RefundPayment → ReleaseReservation → MarkRefunded` | AC06 |
| PAT10 API Gateway | REST regional OpenAPI con authorizer/IAM/throttling | AC20 |
| PAT11 Adapter | `api_academica.py`, `api_pagos.py`, `platform.aws_mock/azure_api` | revisión de código |
| PAT12 Async Request-Reply | 202 + `requestId` + `GET /enrollments/{id}` | AC02, AC04 |
| PAT13 Materialized View | `offer-view`, perfil Firestore | AC01, AC10 |
| PAT14 Claim Check | Objeto temporal + referencia (bucket/objeto/generación) en Pub/Sub; schema prohíbe bytes | AC13, contrato |
| PAT15 Federated Identity | WIF AWS→GCP; OIDC Google→AWS | AC09 |
| PAT16 Dead Letter Queue | 8 DLQ SQS + DLT Pub/Sub + DLQ del stream + alarmas | AC05, AC19 |

No se declaran implementados: Circuit Breaker, Bulkhead, Event Sourcing, Strangler Fig, Scheduler-Agent-Supervisor, Sidecar, microservicios completos o DDD (SPEC §11).

## 3. Secciones de la especificación → artefactos

| SPEC | Artefacto |
|---|---|
| §3 arquitectura y reducciones | [02-arquitectura-objetivo.md](02-arquitectura-objetivo.md), [13-registro-diferencias.md](13-registro-diferencias.md) |
| §4 reglas de negocio | `common/domain.py`, `handlers/mocks.py`, `nexo_gcp/domain.py` |
| §5 secuencias DS-01..08 | handlers homónimos (tabla §3 de 02-arquitectura) |
| §6 contratos | `contracts/openapi.yaml`, `contracts/events/*.schema.json`, `tests/contract` |
| §7 modelo de datos | `common/domain.py` (docstring), `infra/stacks/aws/data.tf`, colecciones Firestore en `services.py` |
| §8 dashboard | `frontend/js/views/ops.js`, `handlers/operations.py` |
| §9 seguridad | [05-seguridad.md](05-seguridad.md) |
| §10 telemetría | [06-observabilidad.md](06-observabilidad.md) |
| §12 IaC/repositorio | `infra/`, `scripts/`, [04-estrategia-despliegue.md](04-estrategia-despliegue.md) |
| §13 FinOps | [07-finops.md](07-finops.md), `fixtures/finops.json` |
| §14 aceptación | [10-validacion-pruebas.md](10-validacion-pruebas.md), `tests/e2e/acceptance.py` |
| §15 guion | [14-guion-demo.md](14-guion-demo.md) |
