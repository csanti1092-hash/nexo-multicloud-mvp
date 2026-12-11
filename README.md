# Universidad Nexo Global · Plataforma de Matrícula Digital — MVP multinube v5

MVP de la **Alternativa A (serverless-first)** del Proyecto Integrador (UTEC · Arquitectura Multinube), construido
desde cero a partir de `SPECIFICATION.md` v2.0 y `architecture/Universidad_Nexo_Global_Arquitectura_Fisica_TO_BE_v3.drawio`,
incorporando lo aprendido hasta el MVP V4.1. Se despliega con **Terraform** desde **GitHub Codespaces** (ruta principal)
o **GitHub Actions** (OIDC/WIF), sobre cuentas reales con permisos limitados:

| Nube | Cuenta | Rol en el MVP |
|---|---|---|
| **AWS** (us-east-1) | Cuenta clásica Free Tier, usuario IAM `admin-terraform` | I-01 Matrícula resiliente (CQRS, SAGA Step Functions, Outbox/EDA), portal, IdP de demo, sistemas corporativos simulados |
| **Azure** | Resource Group `rg-prg-arq-multinube` (suscripción compartida) | **Pagos Digitales** (SUP-02) y **Atención y Reclamos** en App Service F1 + Table Storage + App Insights |
| **GCP** (us-central1) | Proyecto compartido `utec-posgrado-01` (permisos limitados) | I-02 Estudiante 360 e I-03 Evidencias: 5 Cloud Run, 2 Jobs, Pub/Sub, Firestore nombrada, Storage, Scheduler |

```mermaid
flowchart LR
  U([Usuarios por rol]) --> CF[CloudFront + SPA]
  CF --> API[API Gateway + Authorizer RS256]
  API --> SAGA[[Step Functions SAGA]] --> DDB[(DynamoDB estado + Outbox)]
  DDB --> EB{{EventBridge}} --> SQS[[SQS + DLQ]]
  SAGA <-->|API key / webhook HMAC| AZ[Azure · Pagos Digitales]
  SQS -->|WIF sin claves| PS[[Pub/Sub]] --> CR[Cloud Run · E360 / Evidencias] --> FS[(Firestore)]
  API -->|WIF · ID token IAM| CR
  JOBS[Cloud Run Jobs] -->|OIDC Google→AWS| API
```

## Inicio rápido (Codespaces)

```bash
aws configure                                         # admin-terraform, us-east-1
az login --use-device-code && az account set -s "<suscripción>"
gcloud auth login --update-adc && gcloud config set project utec-posgrado-01

make preflight      # valida permisos/cuotas reales en las 3 nubes (no crea nada)
make bootstrap      # backend de estado S3 (una vez)
make configure      # genera infra/environments/demo/*.tfvars (revisar flags sugeridos)
make deploy         # fases 0–7: aws → gcp-base → azure → imagen → gcp-run → portal → seed/smoke → drift
make credentials    # URL del portal y contraseña de las cuentas ficticias
make acceptance     # AC01–AC25 contra el despliegue → evidence/acceptance-*.json
make destroy        # al terminar (conserva el backend)
```

Sin nube: `make test` (42 pruebas: moto, contratos, GCP, Azure) y `make lint` (ruff, fmt, Conftest).

## Estructura

```
aws/            Lambdas (paquete único, handlers separados), ASL de la SAGA, pruebas (moto)
azure/          App Pagos Digitales + Atención y Reclamos (Flask, Table Storage), pruebas
gcp/            Imagen común Cloud Run (5 servicios + 2 jobs), pruebas
frontend/       SPA sin build (ES modules, CSP estricta): vistas por rol + Cloud Operations Dashboard
contracts/      OpenAPI y JSON Schema de eventos + ejemplos
infra/          bootstrap/ · modules/ · stacks/{aws,gcp-base,azure,gcp-run} · environments/demo/*.example
policies/       Policy as Code (Conftest/OPA) sobre el plan + fixtures
scripts/        preflight por nube, bootstrap, configure, tf.sh, deploy, seed, evidence, destroy
tests/          contract/ (CI) · e2e/ (smoke, acceptance, seed contra el despliegue)
docs/           análisis, arquitectura, viabilidad, despliegue, seguridad, observabilidad, FinOps, CI/CD,
                runbook, validación, trazabilidad, historial V4.1, diferencias, guion, ADR, solicitud de permisos
.devcontainer/  Codespaces con Terraform, tflint, AWS/Azure/gcloud CLI, Docker, Conftest
.github/        ci.yml (sin credenciales) · deploy.yml (manual, aprobación) · destroy.yml
```

## Documentación

| # | Documento |
|---|---|
| 01 | [Análisis de artefactos, dependencias, brechas y limitaciones](docs/01-analisis-artefactos.md) |
| 02 | [Arquitectura objetivo](docs/02-arquitectura-objetivo.md) |
| 03 | [Matriz de viabilidad por recurso y alternativas](docs/03-matriz-viabilidad.md) |
| 04 | [Estrategia de despliegue progresiva](docs/04-estrategia-despliegue.md) |
| 05 | [Seguridad](docs/05-seguridad.md) |
| 06 | [Observabilidad](docs/06-observabilidad.md) |
| 07 | [FinOps](docs/07-finops.md) |
| 08 | [CI/CD](docs/08-cicd.md) |
| 09 | [Runbook de despliegue y operación](docs/09-runbook-despliegue.md) |
| 10 | [Validación y pruebas (AC01–AC26)](docs/10-validacion-pruebas.md) |
| 11 | [Trazabilidad requerimiento → código → prueba](docs/11-trazabilidad.md) |
| 12 | [Historial y pasos del MVP hasta V4.1](docs/12-historial-mvp-v4.1.md) |
| 13 | [Registro de diferencias MVP vs TO BE](docs/13-registro-diferencias.md) |
| 14 | [Guion de demostración (5 min)](docs/14-guion-demo.md) |
| — | [ADR](docs/adr/README.md) · [Solicitud de permisos](docs/solicitud-permisos.md) |

## Lo que este MVP no afirma

Disponibilidad 99.9%, soporte de 9 000 usuarios concurrentes, reducción real de deserción, ahorro del 18% ni
cumplimiento regulatorio integral. La autenticación es de **demo** (IdP mock) salvo que se configure Entra ID.
Todos los datos son ficticios. Las cifras de costo son estimaciones, no facturas.

## Estado de verificación de esta entrega

- ✔ 42 pruebas automatizadas sin nube (unitarias con moto, contrato OpenAPI↔Terraform↔Authorizer, GCP, Azure), ruff limpio.
- ✔ Terraform formateado y con sintaxis HCL válida; políticas Conftest verificadas con fixtures bueno/malo.
- ⧗ `terraform validate`/`plan`/`apply` y las pruebas E2E requieren las credenciales del equipo: se ejecutan en
  Codespaces/CI (`ci.yml` corre `validate` + `tflint` en cada push).
