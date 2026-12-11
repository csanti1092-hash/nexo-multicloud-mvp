#!/usr/bin/env bash
# Envoltorio Terraform por stack: init (backend S3 + use_lockfile) · fmt · validate ·
# plan -out · Conftest sobre el plan JSON · apply del plan revisado.
# Uso: scripts/tf.sh <aws|gcp-base|azure|gcp-run> <plan|apply|destroy|output|drift> [-auto]
source "$(dirname "$0")/lib.sh"
STACK="${1:?stack}"; ACTION="${2:?acción}"; AUTO="${3:-}"
DIR="$ROOT/infra/stacks/$STACK"; [[ -d "$DIR" ]] || die "Stack desconocido: $STACK"
BACKEND="$ENV_DIR/backend.hcl"; [[ -f "$BACKEND" ]] || die "Falta $BACKEND (ejecute: make bootstrap)"
VARS="$ENV_DIR/$STACK.tfvars"; [[ -f "$VARS" ]] || die "Falta $VARS (copie $VARS.example)"
PLAN="$DIR/.build/$STACK.tfplan"; mkdir -p "$DIR/.build"
cd "$DIR"

"$TF" init -input=false -reconfigure -backend-config="$BACKEND" -backend-config="key=$STACK/terraform.tfstate" >/dev/null
"$TF" fmt -check -recursive >/dev/null || die "terraform fmt -check falló en $STACK (ejecute: terraform fmt -recursive infra)"
"$TF" validate -no-color >/dev/null

case "$ACTION" in
  plan|apply)
    c_info "[$STACK] plan"
    "$TF" plan -input=false -var-file="$VARS" -out="$PLAN" ${EXTRA_TF_ARGS:-}
    "$TF" show -json "$PLAN" > "$PLAN.json"
    if command -v conftest >/dev/null; then
      c_info "[$STACK] Policy as Code (Conftest)"
      conftest test --policy "$ROOT/policies/terraform" "$PLAN.json" || die "Políticas incumplidas: no se aplica"
    else c_warn "conftest no instalado: se omite validación de políticas"; fi
    if [[ "$ACTION" == "apply" ]]; then
      [[ "$AUTO" == "-auto" ]] || { read -r -p "¿Aplicar el plan de $STACK? (si/no) " a; [[ "$a" == "si" ]] || die "Cancelado"; }
      "$TF" apply -input=false "$PLAN"
      c_ok "[$STACK] aplicado"
    fi ;;
  drift)  # SPEC §12 paso 6: segundo plan sin cambios inesperados
    set +e; "$TF" plan -input=false -var-file="$VARS" -detailed-exitcode -no-color > "$DIR/.build/drift.txt"; rc=$?; set -e
    [[ $rc -eq 0 ]] && c_ok "[$STACK] sin drift" || { c_warn "[$STACK] cambios detectados (ver .build/drift.txt)"; exit 2; } ;;
  destroy)
    [[ "$AUTO" == "-auto" ]] || { read -r -p "Escriba DESTRUIR para eliminar $STACK: " a; [[ "$a" == "DESTRUIR" ]] || die "Cancelado"; }
    "$TF" destroy -input=false -var-file="$VARS" -auto-approve ;;
  output) "$TF" output ;;
  *) die "Acción no soportada: $ACTION" ;;
esac
