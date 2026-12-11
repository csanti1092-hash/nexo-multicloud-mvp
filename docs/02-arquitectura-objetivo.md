# 02 · Arquitectura objetivo del MVP v5 (multinube)

## 1. Rol de cada nube

| Nube | Responsabilidad (Draw.io V3) | Por qué ahí |
|---|---|---|
| **AWS** | Capa 1–4 de **I-01 Matrícula resiliente**, Portal Administrativo (Cloud Operations), IdP de demo, sistemas corporativos simulados (Core Académico/Financiero, LMS, SaaS) | Alternativa A elegida (serverless-first en AWS); cuenta con permisos completos para IAM por función |
| **Azure** | **Pagos Digitales (SUP-02)** y **Atención y Reclamos**; Application Insights | Ubicación indicada por el Draw.io; RG limitado suficiente para App Service + Storage |
| **GCP** | **I-02 Estudiante 360** e **I-03 Evidencias** (Cloud Run, Jobs, Pub/Sub, Firestore, Storage, Scheduler) | Ubicación indicada por el Draw.io; Firestore y Storage con retención/generación para custodia |

## 2. Vista de contenedores (C4 nivel 2)

```mermaid
flowchart TB
  user([Estudiante · Tutor · Auditor · Operaciones · Mesa de Ayuda])
  subgraph AWS["AWS us-east-1"]
    CF[CloudFront + S3 privado OAC<br/>SPA por rol] --> APIGW[API Gateway REST regional<br/>Lambda Authorizer RS256]
    APIGW --> IDP[IdP mock<br/>JWT RS256 · JWKS]
    APIGW --> OFFER[Oferta Académica] --> OV[(Vista Oferta<br/>DynamoDB CQRS)]
    APIGW --> START[Inicio/Consulta SAGA] --> SFN{{Step Functions Standard<br/>SAGA}}
    SFN --> RES[Gestión Reservas] & PAYS[Gestión Pagos] & MAT[Gestión Matrícula]
    RES & MAT --> ACAD[API Académica] --> MOCK[/mock/* IAM<br/>Core · LMS · SaaS/]
    PAYS --> APAG[API Pagos]
    MAT --> QREG[[SQS Registro]] --> PROC[Procesador Registro] --> MOCK
    PROC --> QRES[[SQS Resultado]] --> MAT
    WH[Webhook Pagos HMAC] --> QCONF[[SQS Confirmación]] --> PAYS
    RES & PAYS & MAT --> TXN[(txn: estado + OUTBOX<br/>DynamoDB Streams)]
    TXN --> RELAY[Relay Outbox] --> EB{{EventBridge}}
    EB --> QCB[[SQS Callback]] --> CB[Callback SAGA] --> SFN
    EB --> QCQ[[SQS CQRS]] --> PROJ[Proyector CQRS] --> OV
    EB --> QLMS[[SQS LMS]] --> LMSI[Integración LMS] --> MOCK
    EB --> QTR[[SQS Trazabilidad]] --> TRZ[Trazabilidad] --> TL[(Timeline)]
    EB --> QGCP[[SQS GCP]] --> PUB[Publicador GCP · WIF]
    APIGW --> INT[Integración GCP · WIF]
    APIGW --> OPS[Consulta Trazabilidad<br/>Cloud Operations] --> TL
  end
  subgraph AZ["Azure · Resource Group"]
    PAYAPP[App Service F1<br/>Pagos Digitales + Atención] --> TBL[(Table Storage<br/>libro de pagos)]
    PAYAPP -.-> AI[Application Insights]
  end
  subgraph G["GCP us-central1"]
    PS1[[Pub/Sub Estudiante 360 + DLT]] --> IQ[Identidad y Calidad] --> FS[(Firestore nombrada)]
    IQ --> RISK[Motor de Riesgo] --> FS
    E360[API Estudiante 360] --> FS
    JI[Job Ingesta] --> PS1
    JE[Job Recolección] --> TMP[(Storage temporal)] 
    JE --> PS2[[Pub/Sub Evidencias + DLT]] --> CUS[Validación y Custodia] --> CST[(Storage custodia<br/>retención sin lock)]
    CUS --> FS
    EVA[API Evidencias] --> CST & FS
    SCH[Cloud Scheduler x3] --> JI & JE & RISK
  end
  user --> CF
  APAG -->|X-Api-Key| PAYAPP
  PAYAPP -->|webhook firmado| WH
  PUB -->|STS + IAM Credentials| PS1
  INT -->|ID token audiencia Cloud Run| E360 & EVA & RISK
  OPS -->|SA solo lectura| LOGS[(Cloud Logging / Trace)]
  JI & JE -->|OIDC Google → AWS STS · SigV4| MOCK
  JI & JE -->|API key solo lectura| PAYAPP
```

## 3. Flujos principales

| Flujo | Secuencia (SPEC) | Implementación |
|---|---|---|
| Consulta de oferta | DS-01 | `offer.py` lee sólo DynamoDB; no toca el Core (AC01) |
| Matrícula, pago, fallo y recuperación | DS-02 | `enrollments.py` (202 + requestId) → `enrollment_saga.asl.json` con `waitForTaskToken` para pago y registro; `registration_processor.py` con backoff 2-4-8-16-30 s y DLQ tras 5 recepciones; compensación `refund → release → mark_refunded`; `MANUAL_REVIEW` sin reversa ciega |
| Outbox → proyecciones → GCP | DS-03 | `domain.transition()` escribe estado+outbox en una `TransactWriteItems`; `relay.py` publica en EventBridge; 5 reglas → 5 colas |
| Consolidación y riesgo | DS-04 | `jobs.py ingest` (cursores en Firestore) → Pub/Sub → `/push/e360` (transacción dedupe + identidad + versión) → `/evaluate` |
| Intervención | DS-05 | `/students/{id}/interventions` con auditoría transaccional |
| Evidencias | DS-06 | `jobs.py evidence` (claim check) → `/push/evidence` (SHA-256, `ifGenerationMatch=0`) → `/evidence/{id}/verify|download` |
| Dashboard | DS-07 | `operations.py` combina timeline DynamoDB + Cloud Logging (WIF lectura) por `correlationId` |
| Identidad | DS-08 | Authorizer RS256 + contexto delegado firmado por IAM hacia Cloud Run |

## 4. Identidad entre nubes (sin claves de larga vida)

```mermaid
sequenceDiagram
  participant L as Lambda (rol IAM propio)
  participant GS as Google STS
  participant IC as IAM Credentials
  participant PS as Pub/Sub / Cloud Run
  participant J as Cloud Run Job (SA nx-jobs)
  participant AS as AWS STS
  participant M as API GW /mock/* (IAM)
  L->>L: Firma GetCallerIdentity (SigV4) = subject token
  L->>GS: token-exchange (aws4_request)
  GS-->>L: federated token (condición attribute.aws_role = rol exacto)
  L->>IC: generateAccessToken / generateIdToken (SA dedicada)
  IC-->>L: token 15 min
  L->>PS: publish / invocación IAM
  J->>J: ID token Google (aud = nexo-aws-federation)
  J->>AS: AssumeRoleWithWebIdentity (aud/sub = unique_id de la SA)
  AS-->>J: credenciales temporales (sólo execute-api GET /mock/*)
  J->>M: GET firmado SigV4
```

## 5. Decisiones de reducción respecto del TO BE

Ver [13-registro-diferencias.md](13-registro-diferencias.md) y las ADR en [adr/](adr/). Resumen: API regional compartida (sin private API/VPN), IdP mock (sin Entra), Sync Académica y SNS fuera, BigQuery sustituido por históricos sintéticos, DNS/ACM propios fuera, Azure Pagos real como mock con estado.

## 6. Mapa Draw.io V3 → recursos

| Componente (Draw.io) | Recurso | Archivo |
|---|---|---|
| CloudFront / S3 privado / OAC | `aws_cloudfront_distribution.spa`, `aws_s3_bucket.spa` | `infra/stacks/aws/frontend.tf` |
| API Gateway REST público + Lambda Authorizer | `aws_api_gateway_rest_api.api` (OpenAPI) | `infra/stacks/aws/api.tf`, `aws/src/nexo/handlers/authorizer.py` |
| Oferta Académica / Vista Oferta | `nexo-demo-offer` Lambda / `offer-view` DynamoDB | `offer.py`, `data.tf` |
| Inicio / Consulta SAGA | `nexo-demo-enrollments` | `enrollments.py` |
| Step Functions Standard | `aws_sfn_state_machine.saga` | `aws/statemachine/enrollment_saga.asl.json` |
| Gestión Reservas / Pagos / Matrícula | 3 Lambdas | `saga_*.py` |
| Estado Reservas/Pagos/Matrícula + Outbox | tabla `txn` (single-table) con Streams | `common/domain.py` |
| Relay Outbox / EventBridge | `relay.py` / `aws_cloudwatch_event_bus.domain` | `orchestration.tf` |
| SQS Registro, Resultado, Confirmación, Callback, CQRS, Trazabilidad, LMS, GCP + DLQ | `module.queue` (8) | `modules/aws-queue` |
| Webhook Pagos / API Pagos / API Académica / Procesador Registro | Lambdas | `webhook.py`, `api_pagos.py`, `api_academica.py`, `registration_processor.py` |
| Integración LMS / Publicador GCP / Integración GCP / Callback / Proyector / Trazabilidad | Lambdas | `consumers.py`, `gcp_publisher.py`, `gcp_integration.py`, `callback.py` |
| Consulta Trazas | `operations.py` | Cloud Operations Dashboard |
| Pagos Digitales (Azure) / Atención y Reclamos | `azurerm_linux_web_app.payments` | `azure/payments_app/` |
| Application Insights | `azurerm_application_insights.ai` | `infra/stacks/azure/main.tf` |
| Pub/Sub Estudiante 360 / Evidencias (+DLT) | `google_pubsub_topic.topic` | `gcp-base/main.tf` |
| API Estudiante 360 · Identidad y Calidad · Motor de Riesgo · API Evidencias · Validación y Custodia | 5 `google_cloud_run_v2_service` (imagen común) | `gcp/app/nexo_gcp/services.py` |
| Ingesta SaaS/APIs · Recolección Evidencias | 2 `google_cloud_run_v2_job` | `gcp/app/nexo_gcp/jobs.py` |
| Firestore · Cloud Storage custodia/temporal · Cloud Scheduler | recursos GCP | `gcp-base`, `gcp-run` |
| Workload Identity Federation · Service Accounts | pool/provider + 8 SA | `gcp-base/main.tf` |
| Terraform · Artifact Registry · AWS Budgets · Cloud/Azure Budgets | IaC | `infra/` |
| Site-to-Site VPN · Route 53 · WAF · BigQuery · SNS · Sync Académica · Entra ID | **fuera del MVP** (marcados en el dashboard) | [13-registro-diferencias.md](13-registro-diferencias.md) |
