#!/usr/bin/env bash
# Genera los *.tfvars de cada stack a partir de .nexo.env y variables de entorno,
# si aún no existen (no sobrescribe). Revise los valores antes del plan.
source "$(dirname "$0")/lib.sh"
: "${UNIQUE_SUFFIX:?ejecute make bootstrap}"; : "${STATE_BUCKET:?ejecute make bootstrap}"
P="${NAME_PREFIX:-nexo-demo}"
GCP_PROJECT_ID="${GCP_PROJECT_ID:-utec-posgrado-01}"
AZ_SUB="${AZURE_SUBSCRIPTION_ID:-$(az account show --query id -o tsv 2>/dev/null || echo '<subscription-id>')}"
write() { [[ -f "$ENV_DIR/$1" ]] && { c_warn "$1 ya existe (no se modifica)"; return; }; cat > "$ENV_DIR/$1"; c_ok "creado $1"; }
write aws.tfvars <<T
name_prefix        = "$P"
unique_suffix      = "$UNIQUE_SUFFIX"
auth_mode          = "mock"
payments_provider  = "${PAYMENTS_PROVIDER:-azure}"
azure_app_name     = "$P-pagos-$UNIQUE_SUFFIX"
gcp_enabled        = ${GCP_ENABLED:-true}
gcp_project_id     = "$GCP_PROJECT_ID"
gcp_project_number = "${GCP_PROJECT_NUMBER:-}"
budget_emails      = []
T
write gcp-base.tfvars <<T
project_id    = "$GCP_PROJECT_ID"
name_prefix   = "$P"
unique_suffix = "$UNIQUE_SUFFIX"
state_bucket  = "$STATE_BUCKET"
# Ajuste según evidence/preflight/gcp-*.json (suggestedFlags)
manage_apis               = true
manage_project_iam        = true
create_wif                = true
create_firestore_database = true
T
write azure.tfvars <<T
subscription_id     = "$AZ_SUB"
resource_group_name = "${AZURE_RG:-rg-prg-arq-multinube}"
name_prefix         = "$P"
unique_suffix       = "$UNIQUE_SUFFIX"
state_bucket        = "$STATE_BUCKET"
app_service_sku     = "${AZURE_SKU:-F1}"
T
write gcp-run.tfvars <<T
project_id    = "$GCP_PROJECT_ID"
name_prefix   = "$P"
state_bucket  = "$STATE_BUCKET"
image         = "PENDIENTE: scripts/build-gcp-image.sh actualiza este valor"
azure_enabled = ${AZURE_ENABLED:-true}
T
