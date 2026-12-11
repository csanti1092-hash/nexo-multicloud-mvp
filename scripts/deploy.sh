#!/usr/bin/env bash
# Despliegue progresivo multinube (docs/04-estrategia-despliegue.md).
# Fases: 0 preflight · 1 aws · 2 gcp-base · 3 azure (+app) · 4 imagen + gcp-run · 5 portal · 6 seed+smoke · 7 drift
# Uso: scripts/deploy.sh [all|aws|gcp|azure|frontend] [-auto]
source "$(dirname "$0")/lib.sh"
WHAT="${1:-all}"; AUTO="${2:-}"
[[ -f "$ENV_DIR/backend.hcl" ]] || die "Ejecute primero: make bootstrap && make configure"

phase() { echo; c_info "════ $* ════"; }
if [[ "$WHAT" == "all" ]]; then
  phase "Fase 0 · Preflight (no crea recursos)"
  bash "$ROOT/scripts/preflight/aws.sh"
  bash "$ROOT/scripts/preflight/gcp.sh" || c_warn "Preflight GCP con observaciones"
  bash "$ROOT/scripts/preflight/azure.sh" || c_warn "Preflight Azure con observaciones"
fi
if [[ "$WHAT" == "all" || "$WHAT" == "aws" ]]; then
  phase "Fase 1 · AWS (I-01, mocks, IdP, portal)"
  bash "$ROOT/scripts/tf.sh" aws apply "$AUTO"
fi
if [[ "$WHAT" == "all" || "$WHAT" == "gcp" ]]; then
  phase "Fase 2 · GCP base (SA, WIF, Pub/Sub, Firestore, Storage)"
  bash "$ROOT/scripts/tf.sh" gcp-base apply "$AUTO"
fi
if [[ "$WHAT" == "all" || "$WHAT" == "azure" ]]; then
  phase "Fase 3 · Azure (Pagos Digitales + Atención) en el Resource Group"
  bash "$ROOT/scripts/tf.sh" azure apply "$AUTO"
  bash "$ROOT/scripts/deploy-azure-app.sh"
fi
if [[ "$WHAT" == "all" || "$WHAT" == "gcp" ]]; then
  phase "Fase 4 · Imagen GCP por digest + Cloud Run"
  bash "$ROOT/scripts/build-gcp-image.sh"
  bash "$ROOT/scripts/tf.sh" gcp-run apply "$AUTO"
  EXP=$(tf_out_json gcp-run expected_urls); GOT=$(tf_out_json gcp-run service_urls)
  [[ "$(jq -S . <<<"$EXP")" == "$(jq -S . <<<"$GOT")" ]] && c_ok "URLs Cloud Run deterministas coinciden con las configuradas en AWS" \
    || c_warn "URLs Cloud Run distintas a las esperadas por AWS: revise gcp_project_number en aws.tfvars"
fi
if [[ "$WHAT" == "all" || "$WHAT" == "frontend" ]]; then
  phase "Fase 5 · Portal (SPA)"
  bash "$ROOT/scripts/publish-frontend.sh"
fi
if [[ "$WHAT" == "all" ]]; then
  phase "Fase 6 · Datos de prueba y smoke test"
  bash "$ROOT/scripts/seed.sh"
  python3 "$ROOT/tests/e2e/smoke.py"
  phase "Fase 7 · Segundo plan (drift)"
  for s in aws gcp-base azure gcp-run; do bash "$ROOT/scripts/tf.sh" "$s" drift || true; done
  c_ok "Despliegue completo. Credenciales de demo: make credentials"
fi
