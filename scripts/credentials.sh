#!/usr/bin/env bash
# Muestra cuentas de demo y la contraseña (desde Secrets Manager). No la guarde en el repo.
source "$(dirname "$0")/lib.sh"
need aws jq
PW=$(eval "$(tf_out aws demo_password_command)")
echo "Portal: $(tf_out aws portal_url)"
echo "Contraseña de demo (todas las cuentas ficticias): $PW"
jq -r '.users[] | "  \(.role)\t\(.username)\t\(.displayName)"' "$ROOT/aws/src/nexo/fixtures/seed.json"
