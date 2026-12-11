#!/usr/bin/env bash
# Crea el backend de estado (S3 versionado/cifrado, bloqueo nativo) con estado local.
# Ejecutar UNA vez por cuenta. GITHUB_REPOSITORY=owner/repo crea además OIDC para Actions.
source "$(dirname "$0")/lib.sh"
need aws
cd "$ROOT/infra/bootstrap/aws-state"
"$TF" init -input=false >/dev/null
"$TF" apply -input=false ${CI:+-auto-approve} -var="github_repository=${GITHUB_REPOSITORY_FOR_OIDC:-}"
mkdir -p "$ENV_DIR"
"$TF" output -raw backend_hcl > "$ENV_DIR/backend.hcl"
save_state STATE_BUCKET "$("$TF" output -raw state_bucket)"
save_state UNIQUE_SUFFIX "$("$TF" output -raw unique_suffix)"
save_state GITHUB_ROLE_ARN "$("$TF" output -raw github_role_arn)"
c_ok "Backend listo: $ENV_DIR/backend.hcl · sufijo $(grep UNIQUE_SUFFIX "$STATE_FILE" | cut -d= -f2)"
c_warn "Guarde infra/bootstrap/aws-state/terraform.tfstate fuera del repositorio (contiene IDs de la cuenta)."
