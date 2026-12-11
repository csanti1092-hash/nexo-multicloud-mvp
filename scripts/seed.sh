#!/usr/bin/env bash
# Datos de prueba reproducibles (runId nuevo) por API autenticada como Administrador,
# y ejecución de Jobs GCP (ingesta + recolección) vía la Integración WIF.
source "$(dirname "$0")/lib.sh"
python3 "$ROOT/tests/e2e/seed.py" "$@"
