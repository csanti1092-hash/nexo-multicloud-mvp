#!/usr/bin/env bash
# Funciones comunes de los scripts de despliegue. Uso: source "$(dirname "$0")/lib.sh"
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENV_DIR="$ROOT/infra/environments/${NEXO_ENV:-demo}"
STATE_FILE="$ROOT/.nexo.env"          # valores no secretos generados (sufijo, bucket); ignorado por git
EVIDENCE_DIR="$ROOT/evidence"
TF="${TF_BIN:-$(command -v terraform || command -v tofu || echo terraform)}"

c_info() { printf '\033[1;34m▶ %s\033[0m\n' "$*"; }
c_ok()   { printf '\033[1;32m✔ %s\033[0m\n' "$*"; }
c_warn() { printf '\033[1;33m⚠ %s\033[0m\n' "$*"; }
c_err()  { printf '\033[1;31m✖ %s\033[0m\n' "$*" >&2; }
die()    { c_err "$*"; exit 1; }

need() { for c in "$@"; do command -v "$c" >/dev/null 2>&1 || die "Falta la herramienta '$c' (¿abriste el Codespace con el devcontainer?)"; done; }

load_state() { [[ -f "$STATE_FILE" ]] && set -a && source "$STATE_FILE" && set +a || true; }

save_state() { # save_state CLAVE VALOR
  touch "$STATE_FILE"
  grep -v "^$1=" "$STATE_FILE" > "$STATE_FILE.tmp" || true
  echo "$1=$2" >> "$STATE_FILE.tmp" && mv "$STATE_FILE.tmp" "$STATE_FILE"
}

tf_out() { # tf_out STACK OUTPUT  -> valor crudo
  (cd "$ROOT/infra/stacks/$1" && "$TF" output -raw "$2" 2>/dev/null) || echo ""
}

tf_out_json() { (cd "$ROOT/infra/stacks/$1" && "$TF" output -json "$2" 2>/dev/null) || echo "null"; }

timestamp() { date -u +%Y%m%dT%H%M%SZ; }

load_state
