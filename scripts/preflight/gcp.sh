#!/usr/bin/env bash
# Preflight GCP (proyecto compartido con permisos limitados): prueba permisos reales
# con projects.testIamPermissions, APIs habilitadas y bases Firestore existentes.
# Sugiere los flags de infra/stacks/gcp-base. Resultado: evidence/preflight/gcp-<ts>.json
source "$(dirname "$0")/../lib.sh"
need gcloud jq curl
PROJECT="${GCP_PROJECT_ID:-$(gcloud config get-value project 2>/dev/null)}"
[[ -n "$PROJECT" ]] || die "Defina GCP_PROJECT_ID o 'gcloud config set project <id>'"
OUT="$EVIDENCE_DIR/preflight"; mkdir -p "$OUT"
REPORT="$OUT/gcp-$(timestamp).json"

c_info "Proyecto $PROJECT"
NUM=$(gcloud projects describe "$PROJECT" --format='value(projectNumber)') || die "Sin acceso al proyecto"
echo "  número: $NUM · cuenta: $(gcloud config get-value account 2>/dev/null)"
TOKEN=$(gcloud auth print-access-token)

declare -A CAPS=(
  [manage_apis]="serviceusage.services.enable"
  [manage_project_iam]="resourcemanager.projects.setIamPolicy"
  [create_wif]="iam.workloadIdentityPools.create iam.workloadIdentityPoolProviders.create"
  [service_accounts]="iam.serviceAccounts.create iam.serviceAccounts.setIamPolicy"
  [create_firestore_database]="datastore.databases.create"
  [cloud_run]="run.services.create run.services.setIamPolicy run.jobs.create"
  [pubsub]="pubsub.topics.create pubsub.topics.setIamPolicy pubsub.subscriptions.create"
  [storage]="storage.buckets.create storage.buckets.setIamPolicy"
  [artifact_registry]="artifactregistry.repositories.create"
  [scheduler]="cloudscheduler.jobs.create"
  [billing_budget]="billing.budgets.create"
)
ALL=$(printf '%s\n' "${CAPS[@]}" | tr ' ' '\n' | sort -u | jq -R . | jq -s .)
RESP=$(curl -s -X POST -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  "https://cloudresourcemanager.googleapis.com/v1/projects/$PROJECT:testIamPermissions" \
  -d "$(jq -n --argjson p "$ALL" '{permissions:$p}')")
GRANTED=$(jq '.permissions // []' <<<"$RESP")

c_info "Capacidades (permisos efectivos)"
FLAGS="{}"
for g in "${!CAPS[@]}"; do
  ok=true
  for perm in ${CAPS[$g]}; do jq -e --arg p "$perm" 'index($p)' <<<"$GRANTED" >/dev/null || ok=false; done
  printf '  %-26s %s\n' "$g" "$([[ $ok == true ]] && echo '✔' || echo '✖')"
  FLAGS=$(jq --arg g "$g" --argjson v "$ok" '. + {($g): $v}' <<<"$FLAGS")
done

c_info "APIs requeridas"
ENABLED=$(gcloud services list --enabled --project "$PROJECT" --format='value(config.name)' 2>/dev/null || true)
MISSING=()
for api in run pubsub firestore storage iam iamcredentials sts cloudscheduler artifactregistry logging cloudtrace monitoring; do
  grep -q "^$api.googleapis.com$" <<<"$ENABLED" && echo "  ✔ $api" || { echo "  ✖ $api"; MISSING+=("$api.googleapis.com"); }
done

c_info "Firestore"
gcloud firestore databases list --project "$PROJECT" --format='table(name,locationId,type)' 2>/dev/null || c_warn "No se pudo listar bases Firestore"

c_info "Política de organización (allUsers / dominios permitidos)"
gcloud resource-manager org-policies describe iam.allowedPolicyMemberDomains --project "$PROJECT" --effective --format=json 2>/dev/null \
  | jq -r 'if .listPolicy then "  restringida: allUsers prohibido → el MVP ya NO usa allUsers (Estudiante 360 vía integración AWS)" else "  sin restricción visible" end' \
  || echo "  (sin permiso para leer org-policies)"

SUG=$(jq -n --argjson f "$FLAGS" '{manage_apis:$f.manage_apis, manage_project_iam:$f.manage_project_iam,
  create_wif:$f.create_wif, create_firestore_database:$f.create_firestore_database}')
echo; c_info "Sugerencia para infra/environments/demo/gcp-base.tfvars"
jq -r 'to_entries[] | "  \(.key) = \(.value)"' <<<"$SUG"
BLOCKERS=$(jq '[.service_accounts, .cloud_run, .pubsub, .storage, .artifact_registry] | map(select(.==false)) | length' <<<"$FLAGS")
if [[ "$BLOCKERS" -gt 0 ]]; then
  c_warn "Faltan capacidades base (SA/Cloud Run/PubSub/Storage/AR). Entregue docs/solicitud-permisos.md al administrador."
  c_warn "Alternativa: gcp_enabled=false en AWS (I-02/I-03 deshabilitados) — NO cumple 'dos nubes reales con patrones'."
fi
jq -n --arg ts "$(timestamp)" --arg p "$PROJECT" --arg n "$NUM" --argjson g "$GRANTED" --argjson f "$FLAGS" \
  --argjson s "$SUG" --argjson m "$(printf '%s\n' "${MISSING[@]:-}" | jq -R . | jq -s 'map(select(length>0))')" \
  '{cloud:"gcp", timestamp:$ts, project:$p, projectNumber:$n, granted:$g, capabilities:$f, missingApis:$m, suggestedFlags:$s}' > "$REPORT"
save_state GCP_PROJECT_NUMBER "$NUM"
c_ok "Reporte: ${REPORT#$ROOT/}"
