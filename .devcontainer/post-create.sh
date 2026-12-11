#!/usr/bin/env bash
# Herramientas adicionales del Codespace (versiones fijadas para reproducibilidad).
set -euo pipefail
mkdir -p "$TF_PLUGIN_CACHE_DIR"
pip install --user -q -r requirements-dev.txt
CONFTEST=0.62.0
curl -sSL "https://github.com/open-policy-agent/conftest/releases/download/v${CONFTEST}/conftest_${CONFTEST}_Linux_x86_64.tar.gz" \
  | sudo tar xz -C /usr/local/bin conftest
sudo apt-get update -qq && sudo apt-get install -y -qq jq zip >/dev/null
cat <<MSG

  Nexo Global MVP listo. Siguientes pasos (docs/09-runbook-despliegue.md):
    1) aws configure            (usuario IAM admin-terraform, región us-east-1)
    2) az login --use-device-code && az account set -s <suscripción>
    3) gcloud auth login --update-adc && gcloud config set project utec-posgrado-01
    4) make preflight && make bootstrap && make configure && make deploy

MSG
