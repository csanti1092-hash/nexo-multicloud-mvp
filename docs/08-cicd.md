# 08 · Pipelines CI/CD (GitHub Actions + Codespaces)

## 1. `ci.yml` — en cada push/PR, sin credenciales de nube

| Job | Qué valida | Evidencia |
|---|---|---|
| `python` | Ruff + 42 pruebas (AWS con moto, GCP, Azure, contratos) | `pytest-report` (JUnit) |
| `frontend` | Sintaxis ES modules de la SPA | log |
| `terraform` (matriz 5 stacks) | `fmt -check`, `init -backend=false`, `validate`, `tflint` | log |
| `policies` | Conftest: el fixture bueno pasa y el malo **debe** fallar | log |
| `security` | gitleaks (secretos), Checkov (informativo) | log |
| `build` | Imagen GCP (sin push), ZIP Lambda y ZIP Azure con SHA-256 | artefacto `artifacts` |

## 2. `deploy.yml` — manual, progresivo y con aprobación

- `workflow_dispatch` con `stack ∈ {aws, gcp-base, azure, gcp-run, frontend, smoke}` y `action ∈ {plan, apply}`.
- `environment: demo` → configure *required reviewers* en GitHub para aprobación humana antes de cada apply.
- `concurrency: deploy-demo` evita despliegues simultáneos (además del lock de S3).
- Autenticación federada sin secretos: AWS OIDC (`vars.AWS_ROLE_ARN`, rol creado por el bootstrap con permisos acotados al prefijo), GCP WIF para GitHub (`vars.GCP_WIF_PROVIDER`, `vars.GCP_DEPLOY_SA`) y Azure OIDC (`vars.AZURE_*`) **sólo si el administrador los habilita**; en caso contrario el job emite un *warning* y se despliega desde Codespaces.
- La configuración no secreta (`backend.hcl`, `*.tfvars`) se guarda como **variables** del repositorio (no secrets) y se materializa en el runner.
- Ejecuta exactamente `scripts/tf.sh` (mismo flujo que Codespaces: fmt → validate → plan → Conftest → apply del plan) y publica el resumen del plan en el *job summary*.

## 3. `destroy.yml`

Requiere escribir `DESTRUIR` y aprobación del environment. Destruye AWS desde Actions; GCP/Azure desde Codespaces si no hay federación.

## 4. Configuración inicial en GitHub

```bash
git init -b main && git add -A && git commit -m "MVP multinube v5: estructura inicial"
gh repo create <owner>/nexo-multicloud-mvp --private --source . --push
gh api -X PUT repos/<owner>/nexo-multicloud-mvp/environments/demo   # luego añadir reviewers en la UI
GITHUB_REPOSITORY_FOR_OIDC=<owner>/nexo-multicloud-mvp make bootstrap   # crea OIDC + rol
gh variable set AWS_ROLE_ARN --body "$(cd infra/bootstrap/aws-state && terraform output -raw github_role_arn)"
gh variable set BACKEND_HCL < infra/environments/demo/backend.hcl
gh variable set AWS_TFVARS  < infra/environments/demo/aws.tfvars
gh variable set GCP_BASE_TFVARS < infra/environments/demo/gcp-base.tfvars
gh variable set GCP_RUN_TFVARS  < infra/environments/demo/gcp-run.tfvars
gh variable set AZURE_TFVARS    < infra/environments/demo/azure.tfvars
```

## 5. Codespaces

`.devcontainer/` instala Terraform 1.10.5 + tflint, AWS CLI, Azure CLI, gcloud, Docker-in-Docker, GitHub CLI, Node 22, Python 3.12, Conftest y dependencias de prueba. Es la ruta principal para cuentas con permisos limitados (`make deploy`).
