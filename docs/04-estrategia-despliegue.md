# 04 · Estrategia de despliegue progresiva, segura, automatizada y optimizada en costos

## 1. Fases

| Fase | Qué se despliega | Puerta de calidad para avanzar | Valor demostrable al terminar |
|---|---|---|---|
| 0 · Preflight | Nada (sólo lecturas) | Reportes `evidence/preflight/*.json` sin bloqueantes | Viabilidad real por nube; flags sugeridos |
| B · Bootstrap | Bucket de estado S3 (+ OIDC GitHub opcional) | `backend.hcl` generado | Estado remoto cifrado con bloqueo |
| 1 · AWS | I-01 completo, IdP, mocks, portal, budgets | Conftest OK + plan revisado | Matrícula con `payments_provider=aws-mock` ya funciona de punta a punta |
| 2 · GCP base | SA, WIF, Pub/Sub, Firestore, Storage, AR, rol federado GCP→AWS | Conftest OK | Publicador AWS→GCP puede autenticarse (WIF real) |
| 3 · Azure | App Service + Storage + App Insights (+budget) y código de la app | `/healthz` responde | Pagos reales en Azure (cambiar `payments_provider=azure`) |
| 4 · GCP run | Imagen por digest + 5 servicios + 2 jobs + suscripciones + Scheduler | URLs reales = URLs deterministas esperadas por AWS | I-02/I-03 operativos |
| 5 · Portal | SPA con `config.js` generado | Invalidación CloudFront | Demo por roles |
| 6 · Seed + smoke | runId nuevo, jobs GCP, smoke E2E | `smoke.py` sin fallos | Listo para ensayo |
| 7 · Drift | Segundo `plan -detailed-exitcode` por stack | Sin cambios inesperados | AC24 |

Cada fase es **independiente y reversible** (`scripts/tf.sh <stack> destroy`). Si GCP o Azure no están disponibles, las fases 1 y 5 ya entregan un MVP de I-01 funcional y se declara la excepción (no se finge la nube faltante).

## 2. Orden de stacks y estado remoto

```mermaid
flowchart LR
  BOOT[bootstrap/aws-state<br/>estado local] -->|backend.hcl| AWS[stacks/aws]
  AWS -->|remote_state: account, roles Lambda, webhook, API| GB[stacks/gcp-base]
  AWS -->|remote_state: webhook, HMAC, keys| AZ[stacks/azure]
  GB -->|remote_state: SA, topics, buckets, rol federado| GR[stacks/gcp-run]
  AZ -->|remote_state: app_url| GR
  AWS -->|remote_state: mocks URL, key integración| GR
```

- Un **state por stack** (`<stack>/terraform.tfstate`) en el mismo bucket: permisos y blast radius separados.
- **Convenciones deterministas** evitan un segundo apply de AWS: URLs de Cloud Run (`https://<servicio>-<número>.<región>.run.app`), emails de SA (`nx-<rol>@<proyecto>.iam.gserviceaccount.com`), URL de App Service (`https://<app>.azurewebsites.net`). `deploy.sh` verifica que coincidan.
- Bloqueo nativo de S3 (`use_lockfile = true`, Terraform ≥ 1.10): sin tabla DynamoDB adicional.

## 3. Seguridad del proceso

- Credenciales **interactivas y temporales** en Codespaces (`aws configure` con usuario IAM sin root, `az login --use-device-code`, `gcloud auth login --update-adc`); OIDC/WIF en GitHub Actions. Ningún secreto de nube en el repositorio ni en variables de Actions.
- `scripts/tf.sh` exige `fmt -check`, `validate`, plan guardado, **Conftest** sobre el plan JSON y confirmación explícita antes de `apply` del **mismo** plan revisado.
- Secretos de aplicación generados por Terraform (`random_password`, `tls_private_key`) → Secrets Manager / app settings. Outputs sensibles marcados `sensitive`; `evidence.sh` los excluye.

## 4. Optimización de costos

| Decisión | Efecto |
|---|---|
| Todo serverless con escala a cero (Lambda, Cloud Run `min=0`, App Service F1) | Costo ~0 en reposo |
| Sin VPC/NAT/VPN/WAF/clusters (políticas lo bloquean) | Evita US$30+/mes por NAT |
| DynamoDB on-demand, SQS SSE-SQS, S3 SSE-S3, claves administradas | Sin costo de KMS CMK |
| Logs 7 días, App Insights con tope 0.1 GB/día, Log Analytics 30 días | Telemetría acotada |
| Throttling API (20 rps/40 burst), `maximum_concurrency` SQS, `max_instances=2` | Límite de gasto efectivo (un budget no es un tope) |
| Retención custodia 1 día, temporales 1 día, DLQ 14 días | Limpieza automática |
| `make destroy` al terminar la demo | Costo 0 tras la defensa |

## 5. Ruta Codespaces vs GitHub Actions

| Situación | Ruta |
|---|---|
| Cuentas con permisos limitados (GCP compartido, Azure RG) | **Codespaces** (`make deploy`), credenciales del alumno |
| AWS con OIDC configurado por bootstrap | GitHub Actions `deploy.yml` (plan/apply con aprobación del environment `demo`) |
| GCP/Azure con federación aprobada por el admin | GitHub Actions (vars `GCP_WIF_PROVIDER`, `AZURE_CLIENT_ID`) |

CI (`ci.yml`) **siempre** corre sin credenciales: pruebas, lint, `terraform validate`, tflint, Conftest, gitleaks, Checkov y build de artefactos.
