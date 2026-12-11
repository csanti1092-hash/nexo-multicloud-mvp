#!/usr/bin/env bash
# Destrucción en orden inverso. El backend (bootstrap) NO se destruye.
# Nota: el bucket de custodia tiene retención de demo (1 día): si falla, espere a que venza (SPEC §7).
source "$(dirname "$0")/lib.sh"
AUTO="${1:-}"
bash "$ROOT/scripts/evidence.sh" || c_warn "No se pudo exportar evidencia previa"
for s in gcp-run azure gcp-base aws; do
  c_info "destroy $s"
  bash "$ROOT/scripts/tf.sh" "$s" destroy "$AUTO" || c_warn "destroy $s con errores (ver arriba)"
done
c_ok "Recursos eliminados (backend de estado conservado: infra/bootstrap/aws-state)"
