#!/usr/bin/env bash
# Exporta evidencia NO sensible: outputs, inventario etiquetado por nube, preflight y pruebas.
source "$(dirname "$0")/lib.sh"
RUN="$EVIDENCE_DIR/run-$(timestamp)"; mkdir -p "$RUN"
for s in aws gcp-base azure gcp-run; do
  (cd "$ROOT/infra/stacks/$s" && "$TF" output -json 2>/dev/null | jq 'with_entries(select(.value.sensitive|not)) | map_values(.value)' > "$RUN/outputs-$s.json") || true
done
aws resourcegroupstaggingapi get-resources --tag-filters Key=project,Values=nexo-global \
  --query 'ResourceTagMappingList[].{arn:ResourceARN,tags:Tags}' --output json > "$RUN/inventory-aws.json" 2>/dev/null || true
P=$(tf_out gcp-base project_id)
[[ -n "$P" ]] && gcloud run services list --project "$P" --filter='metadata.labels.project=nexo-global' --format=json > "$RUN/inventory-gcp-run.json" 2>/dev/null || true
[[ -n "$P" ]] && gcloud pubsub topics list --project "$P" --filter='labels.project=nexo-global' --format=json > "$RUN/inventory-gcp-pubsub.json" 2>/dev/null || true
RG=$(tf_out azure resource_group)
[[ -n "$RG" ]] && az resource list -g "$RG" --tag project=nexo-global -o json > "$RUN/inventory-azure.json" 2>/dev/null || true
cp -r "$EVIDENCE_DIR/preflight" "$RUN/" 2>/dev/null || true
cp "$EVIDENCE_DIR"/acceptance-*.json "$RUN/" 2>/dev/null || true
jq -n --arg ts "$(timestamp)" --arg commit "$(git -C "$ROOT" rev-parse HEAD 2>/dev/null || echo n/a)" \
  --argjson files "$(ls "$RUN" | jq -R . | jq -s .)" '{generatedAt:$ts, commit:$commit, files:$files,
  note:"Sin secretos ni datos personales: outputs sensibles excluidos."}' > "$RUN/manifest.json"
c_ok "Evidencia: ${RUN#$ROOT/}"
