# 03 · Matriz de viabilidad por recurso (permisos, verificación y alternativa)

> Principio: **no asumir permisos**. Cada recurso tiene una verificación previa (preflight) y, cuando aplica, un
> flag de Terraform y una alternativa. Ejecute `make preflight` y revise `evidence/preflight/*.json`.

## AWS (cuenta clásica Free Tier, usuario IAM `admin-terraform`)

| Recurso | Permiso / requisito | Verificación | Si no está disponible |
|---|---|---|---|
| Lambda (20 funciones, rol por función) | `lambda:*`, `iam:CreateRole/PutRolePolicy/PassRole` | `preflight/aws.sh` simula acciones IAM | AWS Academy (LabRole) **no sirve**: usar cuenta propia (lección de V4.1) |
| Concurrencia reservada | cuota de cuenta > 10 | `lambda get-account-settings` | No se reserva; `maximum_concurrency` de SQS (ADR-008) |
| API Gateway + logs de acceso | `apigateway:*`; rol CloudWatch a nivel cuenta | `apigateway get-account` | `enable_api_access_logs=false` (métricas siguen activas) |
| Step Functions, DynamoDB, SQS, EventBridge, X-Ray, CloudWatch | servicios incluidos en Free plan | Lista oficial de servicios del Free plan | — |
| CloudFront + S3 | incluidos | — | Servir la SPA vía `api_base_url` no es soportado (requiere CORS); usar CloudFront |
| Secrets Manager (2 secretos) | incluido (US$0.40/secreto/mes tras créditos) | — | SSM Parameter Store SecureString (cambio menor) |
| AWS Budgets | `budgets:ModifyBudget` | simulación | `enable_budget=false` y declarar excepción (AC23) |
| Cost allocation tags | permisos de Billing | — | Filtrar por nombre/stack; documentado en FinOps |
| GitHub OIDC | `iam:CreateOpenIDConnectProvider` | simulación | Desplegar desde Codespaces (ruta principal) |

## Azure (Resource Group `rg-prg-arq-multinube`, suscripción compartida)

| Recurso | Permiso / requisito | Verificación | Si no está disponible |
|---|---|---|---|
| Uso del RG existente | lectura del RG | `az group show` | Pedir acceso; sin RG no hay despliegue Azure → `payments_provider=aws-mock` |
| Crear RG | **no requerido** (data source) | — | — |
| Registro de providers (Web, Storage, Insights, OperationalInsights, Consumption) | sólo a nivel suscripción | `az provider show` | Solicitar al admin; Terraform usa `resource_provider_registrations="none"` |
| App Service Plan F1 Linux + Web App Python 3.12 | Contributor en RG; cuota F1 | conteo de planes F1 | `app_service_sku=B1` (~US$13/mes) o `aws-mock` |
| Storage Account (Table) | Contributor en RG | — | App en memoria (pierde estado al reiniciar; sólo ensayo) |
| Managed Identity + RBAC sobre Storage | `Microsoft.Authorization/roleAssignments/write` | roles efectivos | **Connection string** en app settings (ADR-005) |
| Log Analytics + App Insights | Contributor en RG | providers registrados | `enable_monitoring=false` |
| Presupuesto de RG | `Microsoft.Consumption/budgets/write` | provider Consumption | `enable_budget=false` y declarar bloqueo |
| Entra ID App Registration (AUTH_MODE=entra) | permisos de directorio | `az ad app list` | `AUTH_MODE=mock` declarado en UI (ADR-004) |
| OIDC GitHub → Azure | App Registration federada | — | Desplegar Azure desde Codespaces (`az login`) |

## GCP (proyecto compartido `utec-posgrado-01`, permisos limitados)

| Recurso | Permiso | Flag | Alternativa |
|---|---|---|---|
| Habilitar APIs | `serviceusage.services.enable` | `manage_apis` | Admin habilita la lista de `docs/solicitud-permisos.md` |
| Cuentas de servicio (8) | `iam.serviceAccounts.create/setIamPolicy` | — (base) | **Bloqueante**: solicitar `roles/iam.serviceAccountAdmin` |
| Pool/Provider WIF | `iam.workloadIdentityPools.create` | `create_wif` | Admin crea pool `nexo-aws-pool` y provider `nexo-aws` con la condición documentada; Terraform sólo crea bindings |
| Bindings de proyecto (datastore.user, cloudtrace.agent, logging.viewer) | `resourcemanager.projects.setIamPolicy` | `manage_project_iam` | Output `project_iam_bindings_for_admin` con comandos exactos |
| Firestore | `datastore.databases.create` | `create_firestore_database` | Usar `(default)` existente (colecciones con prefijo) |
| Cloud Run services/jobs + IAM por recurso | `run.services.create`, `run.services.setIamPolicy` | — (base) | Bloqueante para I-02/I-03 |
| Pub/Sub temas/suscripciones + IAM por recurso | `pubsub.topics.create/setIamPolicy` | — (base) | Bloqueante |
| Storage buckets + IAM por bucket | `storage.buckets.create/setIamPolicy` | — (base) | Bloqueante |
| Artifact Registry | `artifactregistry.repositories.create` | — | Repositorio existente del curso (cambiar `artifact_registry`) |
| Cloud Scheduler | `cloudscheduler.jobs.create` | `scheduler_paused` | Ejecutar jobs desde el panel (`/v1/demo/jobs/*`) |
| URL firmadas V4 (signBlob sobre sí misma) | `iam.serviceAccounts.setIamPolicy` | `enable_signed_urls` | Descarga proxy `data:` (modo `inline-proxy`) |
| Invocación pública (`allUsers`) | política de organización | — | **No se usa** (ADR-006) |
| Presupuesto GCP | `billing.budgets.create` en cuenta de facturación | — | Bloqueo explícito declarado en FinOps (AC23) |

## Federación entre nubes

| Mecanismo | Requisito | Verificación |
|---|---|---|
| AWS → GCP (WIF) | provider AWS con `attribute_condition` por rol exacto | `AC09` (Pub/Sub acepta y Firestore escribe) |
| GCP → AWS (OIDC Google) | rol IAM con condiciones `aud`/`oaud`/`sub` = SA de jobs | Job de ingesta lee `/mock/*/signals` |
| AWS → Azure | API key en Secrets Manager / app settings | `capture` devuelve 200 |
| Azure → AWS | HMAC + timestamp ±300 s | Webhook 202 |
