# Evidencia (generada, sin secretos)

| Comando | Archivo | Uso |
|---|---|---|
| `make preflight` | `preflight/{aws,gcp,azure}-<ts>.json` | Viabilidad por nube y flags sugeridos |
| `make acceptance` | `acceptance-<ts>.json` | AC01–AC25: PASS/FAIL, commit, correlationId, duración |
| `make evidence` | `run-<ts>/` (outputs no sensibles, inventario etiquetado AWS/GCP/Azure, manifest) | AC23/AC24 |

Los archivos generados están en `.gitignore`: revíselos antes de publicarlos (no deben contener IDs sensibles
que el equipo no quiera exponer). Nunca se exportan outputs marcados `sensitive`.
