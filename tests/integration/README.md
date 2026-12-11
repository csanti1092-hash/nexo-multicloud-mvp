# Pruebas de integración

- **Locales (sin nube):** `aws/tests` usa **moto** para ejercitar DynamoDB real (transacciones, condiciones,
  outbox, idempotencia, reglas del Core mock). Se ejecutan con `make test` y en `ci.yml`.
- **Contra el despliegue:** `tests/e2e/smoke.py` y `tests/e2e/acceptance.py` (ver docs/10-validacion-pruebas.md).
