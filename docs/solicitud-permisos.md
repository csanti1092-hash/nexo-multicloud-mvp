# Solicitud de permisos para administradores (GCP y Azure)

Plantilla para enviar al administrador del proyecto/suscripción compartidos. Pide **lo mínimo** y ofrece una
alternativa para cada punto. Generada a partir de `scripts/preflight/*.sh`.

## GCP · proyecto `utec-posgrado-01`

### 1. APIs a habilitar (si `manage_apis=false`)
```
run.googleapis.com pubsub.googleapis.com firestore.googleapis.com storage.googleapis.com iam.googleapis.com
iamcredentials.googleapis.com sts.googleapis.com cloudscheduler.googleapis.com artifactregistry.googleapis.com
logging.googleapis.com cloudtrace.googleapis.com monitoring.googleapis.com cloudresourcemanager.googleapis.com
```

### 2. Roles para la cuenta del alumno (preferible acotados por condición `resource.name.startsWith("…nexo-demo")` cuando el recurso lo admita)

| Rol | Para qué |
|---|---|
| `roles/iam.serviceAccountAdmin` | Crear las 8 SA `nx-*` y sus bindings por recurso |
| `roles/run.admin` | Servicios y Jobs Cloud Run + IAM por servicio |
| `roles/pubsub.admin` | Temas, suscripciones, DLT e IAM por tema |
| `roles/storage.admin` (o bucket-scoped) | Buckets temporal/custodia + IAM por bucket |
| `roles/artifactregistry.admin` | Repositorio `nexo-demo-images` |
| `roles/cloudscheduler.admin` | 3 jobs de Scheduler |
| `roles/datastore.owner` | Base Firestore nombrada `nexo-demo-db` |
| `roles/iam.workloadIdentityPoolAdmin` | Pool/provider WIF AWS (o ver punto 4) |

### 3. Bindings a nivel de proyecto (si `manage_project_iam=false`)
Ejecutar los comandos del output `project_iam_bindings_for_admin` del stack `gcp-base` (datastore.user, cloudtrace.agent para 3 SA runtime; logging.viewer para `nx-aws-observability`).

### 4. Pool WIF creado por el administrador (si `create_wif=false`)
```bash
gcloud iam workload-identity-pools create nexo-aws-pool --location=global --display-name="Nexo AWS (MVP)"
gcloud iam workload-identity-pools providers create-aws nexo-aws --location=global \
  --workload-identity-pool=nexo-aws-pool --account-id=<AWS_ACCOUNT_ID> \
  --attribute-mapping="google.subject=assertion.arn,attribute.aws_role=assertion.arn.contains('assumed-role') ? assertion.arn.extract('{account_arn}assumed-role/') + 'assumed-role/' + assertion.arn.extract('assumed-role/{role_name}/') : assertion.arn" \
  --attribute-condition="attribute.aws_role in ['arn:aws:sts::<AWS_ACCOUNT_ID>:assumed-role/nexo-demo-gcp-publisher','arn:aws:sts::<AWS_ACCOUNT_ID>:assumed-role/nexo-demo-gcp-integration','arn:aws:sts::<AWS_ACCOUNT_ID>:assumed-role/nexo-demo-operations']"
```

### 5. Presupuesto (opcional, AC23)
Crear en la cuenta de facturación un presupuesto de US$20 filtrado por `labels.project=nexo-global` con alertas 50/80/100% o declarar que no es posible.

## Azure · Resource Group `rg-prg-arq-multinube`

| Solicitud | Para qué | Alternativa si se rechaza |
|---|---|---|
| Registrar providers `Microsoft.Web`, `Microsoft.Storage`, `Microsoft.Insights`, `Microsoft.OperationalInsights`, `Microsoft.Consumption` en la suscripción | App Service, Storage, App Insights, presupuesto | Sin monitoring/presupuesto (`enable_monitoring=false`, `enable_budget=false`) |
| Confirmar rol **Contributor** en el RG | Crear recursos en el RG | `payments_provider=aws-mock` |
| Cuota de 1 plan App Service F1 Linux (o permiso para B1) | Hosting gratuito | B1 (~US$13/mes) o `aws-mock` |
| (Opcional) App Registration SPA+API con roles y credencial federada para GitHub | `AUTH_MODE=entra` y CD por OIDC | `AUTH_MODE=mock` y despliegue desde Codespaces |
