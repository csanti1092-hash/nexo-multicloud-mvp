# Sistemas corporativos simulados

Los mocks tienen **estado persistente y contratos HTTP** (SPEC §6.1); no devuelven 200 fijos.

| Sistema | Dónde | Código | Datos |
|---|---|---|---|
| Core Académico, Core Financiero, LMS, Salesforce, Bolsa laboral, Encuestas, Proctoring, M365 | AWS Lambda tras `/mock/*` (IAM SigV4) + DynamoDB `mock-state` | `aws/src/nexo/handlers/mocks.py` | `aws/src/nexo/fixtures/seed.json` (fuente única; la imagen GCP la incluye) |
| Pagos Digitales (SUP-02), Atención y Reclamos | Azure App Service + Table Storage | `azure/payments_app/app.py` | `azure/payments_app/fixtures.json` |

Escenarios de fallo (sólo Administrador): `happy`, `transient`, `lost_response`, `uncertain`, `definitive`,
`duplicate_webhook`, `relay_failure`, `core_down`. Reinicio idempotente con `runId` nuevo (`POST /v1/demo/reset`).
