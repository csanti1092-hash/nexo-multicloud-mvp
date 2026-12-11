#!/usr/bin/env bash
# Preflight Azure: suscripción compartida + Resource Group asignado (sin crear nada).
# Verifica rol efectivo en el RG, registro de resource providers (no podemos
# registrarlos) y sugiere SKU/flags. Resultado: evidence/preflight/azure-<ts>.json
source "$(dirname "$0")/../lib.sh"
need az jq
RG="${AZURE_RG:-rg-prg-arq-multinube}"
OUT="$EVIDENCE_DIR/preflight"; mkdir -p "$OUT"
REPORT="$OUT/azure-$(timestamp).json"

c_info "Cuenta"
ACC=$(az account show -o json) || die "Ejecute: az login --use-device-code"
SUB=$(jq -r .id <<<"$ACC"); echo "  Suscripción: $(jq -r .name <<<"$ACC") ($SUB)"
ME=$(az ad signed-in-user show --query id -o tsv 2>/dev/null || echo "")

c_info "Resource Group '$RG'"
RGJ=$(az group show -n "$RG" -o json 2>/dev/null) || die "No existe o no tiene acceso al RG $RG"
LOC=$(jq -r .location <<<"$RGJ"); echo "  Región: $LOC"

c_info "Roles efectivos en el RG"
ROLES="[]"
if [[ -n "$ME" ]]; then
  ROLES=$(az role assignment list --assignee "$ME" --scope "$(jq -r .id <<<"$RGJ")" --include-inherited --query '[].roleDefinitionName' -o json 2>/dev/null || echo '[]')
fi
echo "  $(jq -r 'join(", ")' <<<"$ROLES")"
CAN_RBAC=$(jq 'any(.[]; .=="Owner" or .=="User Access Administrator" or .=="Role Based Access Control Administrator")' <<<"$ROLES")
[[ "$CAN_RBAC" == "true" ]] || c_warn "Sin permiso para role assignments: la app usará connection string (ADR-005), no Managed Identity+RBAC"

c_info "Resource providers (no se registran desde Terraform: resource_provider_registrations=none)"
PROV="{}"
for p in Microsoft.Web Microsoft.Storage Microsoft.Insights Microsoft.OperationalInsights Microsoft.Consumption; do
  st=$(az provider show -n "$p" --query registrationState -o tsv 2>/dev/null || echo "Unknown")
  printf '  %-32s %s\n' "$p" "$st"
  PROV=$(jq --arg p "$p" --arg s "$st" '. + {($p): $s}' <<<"$PROV")
  [[ "$st" == "Registered" ]] || c_warn "$p no registrado: pedir al administrador 'az provider register -n $p'"
done

c_info "Cuota App Service Free (F1)"
F1=$(az appservice plan list --query "[?sku.name=='F1'] | length(@)" -o tsv 2>/dev/null || echo "?")
echo "  Planes F1 visibles en la suscripción: $F1 (límite habitual: 10 por región/suscripción)"
SKU="F1"; [[ "$F1" != "?" && "$F1" -ge 10 ]] && SKU="B1" && c_warn "Cuota F1 posiblemente agotada: use app_service_sku=B1 (~US\$13/mes) o payments_provider=aws-mock"

c_info "Entra ID (App Registration para AUTH_MODE=entra)"
if az ad app list --show-mine --query 'length(@)' -o tsv >/dev/null 2>&1; then
  echo "  Lectura de directorio OK. Crear App Registration puede seguir restringido por política del tenant."
else
  c_warn "Sin acceso a Microsoft Graph: usar AUTH_MODE=mock (contingencia declarada en la UI)"
fi

jq -n --arg ts "$(timestamp)" --arg sub "$SUB" --arg rg "$RG" --arg loc "$LOC" --argjson roles "$ROLES" \
  --argjson prov "$PROV" --arg sku "$SKU" --argjson rbac "$CAN_RBAC" \
  '{cloud:"azure", timestamp:$ts, subscription:$sub, resourceGroup:$rg, location:$loc, roles:$roles,
    providers:$prov, canAssignRoles:$rbac, suggested:{app_service_sku:$sku, auth_mode:"mock"}}' > "$REPORT"
c_ok "Reporte: ${REPORT#$ROOT/}"
