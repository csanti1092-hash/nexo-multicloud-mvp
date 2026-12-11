#!/usr/bin/env bash
# Publica el código de Pagos Digitales en el App Service creado por Terraform (zip deploy + build Oryx).
source "$(dirname "$0")/lib.sh"
need az zip
APP=$(tf_out azure app_name); RG=$(tf_out azure resource_group)
[[ -n "$APP" ]] || die "Aplique primero el stack azure"
PKG="$ROOT/azure/.build/payments_app.zip"; mkdir -p "$(dirname "$PKG")"; rm -f "$PKG"
(cd "$ROOT/azure/payments_app" && zip -qr "$PKG" . -x '__pycache__/*' '*.pyc')
c_info "az webapp deploy → $APP"
az webapp deploy --resource-group "$RG" --name "$APP" --src-path "$PKG" --type zip --async false >/dev/null
URL=$(tf_out azure app_url)
for i in {1..20}; do curl -fsS "$URL/healthz" >/dev/null 2>&1 && { c_ok "Azure Pagos Digitales en línea: $URL"; exit 0; }; sleep 6; done
c_warn "La app aún no responde (F1 tiene arranque en frío). Reintente: curl $URL/healthz"
