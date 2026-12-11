# 01 · Análisis de artefactos, dependencias, brechas y limitaciones

**Fuentes analizadas** (copiadas sin cambios en el repositorio):

| Artefacto | Ubicación | Contenido relevante |
|---|---|---|
| `SPECIFICATION.md` v2.0 (Hito 4, Alternativa A serverless-first) | raíz | 11 funcionalidades (F01–F11), 26 criterios (AC01–AC26), 16 patrones (PAT01–PAT16), contratos, modelo de datos, seguridad, telemetría, FinOps, guion de 5 min |
| `Universidad_Nexo_Global_Arquitectura_Fisica_TO_BE_v3.drawio` | `architecture/` | Pestaña 01: 6 capas (canales, APIs, aplicación, middleware, backend, transversales) en AWS / GCP / Azure / on-prem. Pestaña 02: matriz de 25 conectores de continuidad |
| Historial del MVP V4.1 | contexto del proyecto (ver [12-historial-mvp-v4.1.md](12-historial-mvp-v4.1.md)) | Restricciones reales encontradas: AWS Academy, cambio de cuenta, preflight por nube, mejoras V4 |

## 1. Requerimientos extraídos

### 1.1 Funcionales (todos implementados; ver [11-trazabilidad.md](11-trazabilidad.md))

| ID | Resumen | Nube principal |
|---|---|---|
| F01 | Consulta de oferta con cupos (CQRS, sin Core) | AWS |
| F02 | Validar → reservar → pagar → matricular (SAGA) | AWS + Azure |
| F03 | Simular timeout después del pago | AWS (mock Core) |
| F04 | Recuperación sin nuevo cobro; compensación | AWS + Azure |
| F05 | Estado/trazabilidad y actualización LMS por evento | AWS |
| F06 | Sincronización AWS→GCP e ingesta de señales | AWS → GCP |
| F07 | Perfil integral por código canónico | GCP |
| F08 | Riesgo explicable | GCP |
| F09 | Intervención del tutor | GCP |
| F10 | Recolección y custodia de evidencias | GCP |
| F11 | Expediente, verificación de integridad, control de acceso | GCP (vía AWS) |
| V4-1 | Login por alumno (cuentas por rol) | AWS (IdP mock) |
| V4-2 | Matrícula de 1..6 cursos con **un solo cobro** | AWS + Azure |
| V4-3 | Horario con detección de cruces | AWS |
| V4-4 | Pantallas por rol incl. **Mesa de Ayuda** y **Operaciones** | SPA |

> V4-1..V4-4 provienen del MVP V4/V4.1 y no están en la tabla F01–F11 de la especificación; se mantienen por acuerdo del equipo y se registran en [13-registro-diferencias.md](13-registro-diferencias.md).

### 1.2 No funcionales clave

- **IaC obligatoria** para todo recurso; prerrequisitos externos documentados (SPEC §12).
- **Mínimo dos nubes reales** (AWS + GCP) y **tres patrones inequívocos** (CQRS, SAGA, EDA).
- **WIF real AWS→GCP**, sin claves JSON de cuentas de servicio.
- Telemetría real en **ambos** proveedores (X-Ray y Cloud Trace), correlación por `correlationId`.
- Costos estimados por nube, etiquetas/labels, presupuestos o bloqueo explícito.
- Datos 100% ficticios; nada de secretos en repositorio, outputs o evidencias.

## 2. Dependencias identificadas

```mermaid
flowchart LR
  subgraph AWS
    API[API Gateway + Authorizer] --> SAGA[Step Functions]
    SAGA --> DDB[(DynamoDB txn + Streams)]
    DDB --> RELAY[Relay Outbox] --> EB[EventBridge]
    EB --> Q[SQS x8 + DLQ]
    MOCKS[/mock/* IAM/]
  end
  subgraph Azure
    PAY[Pagos Digitales] -->|webhook HMAC| API
  end
  subgraph GCP
    PS[Pub/Sub] --> CR[Cloud Run x5]
    CR --> FS[(Firestore)]
    JOBS[Cloud Run Jobs x2] --> PS
    JOBS --> GCS[(Storage temp/custodia)]
  end
  Q -->|WIF AWS→GCP| PS
  API -->|WIF ID token| CR
  JOBS -->|OIDC Google→AWS STS| MOCKS
  JOBS -->|API key| PAY
```

| Dependencia | Tipo | Cómo se resolvió |
|---|---|---|
| AWS necesita URL de Cloud Run y SA de GCP; GCP necesita ARN de roles AWS | **Circular entre stacks** | Nombres deterministas (URL Cloud Run `https://SERVICIO-NUMERO.REGION.run.app`, emails `nx-*@proyecto`), y GCP lee el state de AWS (`terraform_remote_state`). Orden: aws → gcp-base → azure → gcp-run (ADR-003) |
| Azure necesita URL del webhook y HMAC; AWS necesita URL de Azure | Circular | URL determinista `https://<app>.azurewebsites.net`; Azure lee el state de AWS |
| Authorizer necesita la clave pública; el IdP la sirve en el mismo API | Circular en Terraform | Clave pública inyectada por variable de entorno (no secreta); issuer lógico fijo (ADR-004) |
| Lambdas que llaman `/mock/*` dependen del ID del API, y el API integra Lambdas | Ciclo en el grafo | Dos módulos (`fn` integrados al API, `fn_api` llamadores) |
| Jobs GCP leen mocks de AWS | Credenciales cruzadas | Federación inversa OIDC Google → AWS STS (rol creado en el stack gcp-base) |
| Estado remoto común para leer outputs entre stacks | Prerrequisito | Bootstrap S3 (versionado, cifrado, `use_lockfile`) |

## 3. Brechas detectadas (artefactos vs. realidad)

| # | Brecha | Origen | Resolución en v5 |
|---|---|---|---|
| B1 | La especificación dice "Azure Pagos no se despliega" (mock en AWS) pero el Draw.io V3 ubica **Pagos Digitales** y **Atención y Reclamos** en Azure y el encargo exige integrar Azure | SPEC §3 capa 5 vs Draw.io | Se despliegan ambos mocks en **Azure App Service** dentro del Resource Group; contingencia `payments_provider=aws-mock` con el mismo contrato (ADR-002) |
| B2 | La especificación asume **Entra ID**; el acceso Azure es sólo a un Resource Group (sin permisos de directorio verificados) | SPEC §9, DEP-01 | `AUTH_MODE=mock` con IdP RS256 declarado en la UI; adaptador listo para Entra (ADR-004) |
| B3 | **Cloud Run Estudiante 360 con invocación de usuario** requiere `allUsers`; proyectos universitarios suelen restringir dominios (`iam.allowedPolicyMemberDomains`) | SPEC §9 | Todo acceso de usuario a GCP pasa por la Integración GCP de AWS con ID token IAM y contexto delegado; **ningún servicio Cloud Run es público** (ADR-006) |
| B4 | Proyecto GCP **compartido** con permisos limitados: crear APIs, IAM de proyecto, pool WIF o la base `(default)` de Firestore puede estar prohibido | Encargo | Flags por capacidad + preflight con `testIamPermissions`; base Firestore **nombrada**; solicitud formal al admin (docs/solicitud-permisos.md) |
| B5 | Cuenta AWS nueva: concurrencia de Lambda de cuenta suele ser **10** → no se puede reservar concurrencia | SPEC §12 ("Lambda reserved concurrency") | Load leveling con `maximum_concurrency` de SQS (no requiere reserva) (ADR-008) |
| B6 | Azure Contributor de RG **no puede registrar resource providers ni crear role assignments** | Encargo | `resource_provider_registrations="none"`; connection string en app settings en lugar de Managed Identity + RBAC (ADR-005) |
| B7 | Linux Consumption de Azure Functions en retiro (2028) y Flex requiere RBAC/identidad para almacenamiento | Plataforma | App Service **F1 (gratuito)** Linux con Python 3.12; B1 si la cuota F1 está agotada |
| B8 | La especificación indica "Grupo 4"; el equipo del proyecto es el Grupo 5 | SPEC encabezado | Confirmar con el equipo; no afecta la implementación |
| B9 | Plazo del enunciado (6-dic) ya vencido según el documento | SPEC §1 | Confirmar reprogramación con el docente |
| B10 | ADOT (OpenTelemetry) en Lambda requiere capa con ARN por versión/región | SPEC §10 | X-Ray nativo activo + W3C `traceparent` propio; capa ADOT opcional por variable (ADR-009) |

## 4. Limitaciones por nube (y su tratamiento)

| Nube | Acceso real | Limitaciones | Diseño resultante |
|---|---|---|---|
| **AWS** | Cuenta clásica Free Tier, usuario IAM `admin-terraform` | Free plan limita servicios (todos los del MVP están incluidos: Lambda, API Gateway, Step Functions, DynamoDB, SQS, EventBridge, S3, CloudFront, X-Ray, CloudWatch, Secrets Manager, Budgets); créditos finitos; concurrencia baja; sin Organizations/Control Tower | **Núcleo transaccional** (I-01), IdP de demo, mocks, portal y estado de Terraform. Todo serverless con costo por uso; sin NAT/VPC/WAF |
| **Azure** | Contributor (presumible) en `rg-prg-arq-multinube`, suscripción compartida | No crear RG, no registrar providers, no RBAC, probable sin Entra App Registration; cuota F1 compartida | **Pagos Digitales (SUP-02)** y **Atención y Reclamos** como App Service F1 + Table Storage; Application Insights con tope diario; presupuesto a nivel RG si hay permiso |
| **GCP** | Proyecto compartido `utec-posgrado-01`, permisos limitados | Posible falta de `serviceusage`, `setIamPolicy` de proyecto, `workloadIdentityPoolAdmin`, presupuesto de facturación; base `(default)` de Firestore ocupada; políticas de organización | **I-02 y I-03** (Cloud Run, Jobs, Pub/Sub, Firestore nombrada, Storage); cada capacidad elevada con flag y alternativa; sin presupuesto GCP salvo permiso de facturación (bloqueo documentado) |

## 5. Riesgos y mitigación

| Riesgo | Prob. | Impacto | Mitigación |
|---|---|---|---|
| Permisos GCP insuficientes para WIF | Media | Alto (F06/F07/F11) | Preflight antes de desplegar; `create_wif=false` con pool creado por admin; solicitud formal |
| Cuota F1 de Azure agotada | Media | Medio | `app_service_sku=B1` o `payments_provider=aws-mock` |
| Arranque en frío (F1 / Cloud Run min 0) en la demo | Alta | Bajo | Ensayo previo, `seed` antes de exponer, polling con backoff en la UI |
| Créditos AWS consumidos | Baja | Medio | Budget con alertas, throttling, sin recursos permanentes, `make destroy` |
| Retención del bucket de custodia impide destroy inmediato | Alta | Bajo | Retención de demo 1 día sin lock; esperar y repetir destroy (documentado) |
