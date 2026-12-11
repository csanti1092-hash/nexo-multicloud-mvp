# 09 · Runbook de despliegue, operación y limpieza (GitHub Codespaces)

## 0. Requisitos previos (externos a Terraform, documentados)

| Nube | Requisito |
|---|---|
| AWS | Cuenta propia (no AWS Academy), usuario IAM `admin-terraform` con MFA y access key **sólo en el Codespace** (`aws configure`); región `us-east-1` |
| Azure | Acceso al RG `rg-prg-arq-multinube` en la suscripción del curso; providers registrados (ver preflight) |
| GCP | Acceso al proyecto `utec-posgrado-01`; capacidades mínimas de `docs/solicitud-permisos.md` |
| GitHub | Repositorio propio; Codespaces habilitado (máquina de 2 núcleos/8 GB es suficiente) |

## 1. Abrir el Codespace y autenticarse

```bash
# En GitHub: Code ▸ Codespaces ▸ Create codespace on main (usa .devcontainer/)
aws configure                                   # access key de admin-terraform, región us-east-1
az login --use-device-code && az account set -s "<suscripción>"
gcloud auth login --update-adc && gcloud config set project utec-posgrado-01
```

## 2. Preflight (no crea nada)

```bash
make preflight
# Revise evidence/preflight/{aws,gcp,azure}-*.json y la sugerencia de flags de GCP
```

Decisiones según el resultado:
- GCP sin `create_wif` → pedir al admin el pool/provider (sección 4 de `solicitud-permisos.md`) y usar `create_wif=false`.
- GCP sin `manage_project_iam` → `manage_project_iam=false` y entregar el output `project_iam_bindings_for_admin`.
- Azure con cuota F1 agotada → `AZURE_SKU=B1` o `PAYMENTS_PROVIDER=aws-mock`.

## 3. Backend y configuración

```bash
make bootstrap                 # bucket S3 de estado (una vez); guarda sufijo en .nexo.env
make configure                 # genera infra/environments/demo/*.tfvars (revisar y ajustar flags)
```

## 4. Despliegue progresivo

```bash
make deploy                    # fases 0–7 con confirmación antes de cada apply
# o por partes:
bash scripts/deploy.sh aws
bash scripts/deploy.sh gcp      # gcp-base (+ imagen + gcp-run si azure ya existe)
bash scripts/deploy.sh azure
bash scripts/deploy.sh gcp
bash scripts/deploy.sh frontend
```

> Orden obligatorio: `aws → gcp-base → azure → gcp-run`. `scripts/deploy.sh all` lo respeta.

## 5. Datos de prueba, smoke y aceptación

```bash
make seed                      # runId nuevo + jobs GCP de ingesta y evidencias + riesgo
make smoke                     # 5 verificaciones E2E
make acceptance                # AC01–AC25 → evidence/acceptance-<ts>.json (≈10 min)
python3 tests/e2e/acceptance.py AC05 --slow   # incluye caso incierto (MANUAL_REVIEW, ~4 min)
make credentials               # URL del portal, cuentas y contraseña de demo
```

## 6. Verificaciones manuales sugeridas

| Qué | Dónde |
|---|---|
| Historial de la SAGA (fallo, reintento, compensación) | Step Functions ▸ `nexo-demo-enrollment-saga` |
| Trazas | X-Ray ▸ Traces / Cloud Trace ▸ Trace explorer (enlaces desde el dashboard) |
| Mensajes Pub/Sub y DLT | Pub/Sub ▸ `nexo-demo-*-dlt-hold` |
| Catálogo y custodia | Firestore (base `nexo-demo-db`) ▸ `evidence`, `audit`; Storage ▸ bucket `custody` (retención visible) |
| Libro de pagos | Azure ▸ Storage ▸ Tables ▸ `paymentorders` |
| WIF | GCP IAM ▸ Workload Identity Federation ▸ `nexo-aws-pool` (condición por rol) |

## 7. Procedimientos operativos

### 7.1 Redrive controlado de DLQ (PAT16) {#redrive}
1. Revisar el mensaje en la DLQ (`aws sqs receive-message --queue-url <dlq> --visibility-timeout 0`), identificar `correlationId` y causa.
2. Corregir la causa (escenario, mock, configuración).
3. Redrive idempotente: `aws sqs start-message-move-task --source-arn <dlq-arn>` (los consumidores deduplican por `eventId`).
4. Confirmar en el dashboard que la operación terminó y que `duplicate_suppressed` no indica efectos dobles.

### 7.2 Outbox pendiente (stream expirado o relay caído, AC18)
Panel Operaciones ▸ *Runbook: reenviar outbox* (`POST /v1/demo/outbox/replay`): re-publica ítems sin `publishedAt`.

### 7.3 Solicitud en `MANUAL_REVIEW`
No reembolsar a ciegas. Consultar el Core por `registerId` (mock: `GET /mock/core/registrations/{id}` firmado) y el estado del pago en Azure (`GET /api/payment-orders/{id}`); decidir registrar o revertir con evidencia y dejar constancia.

### 7.4 DLT de Pub/Sub
Inspeccionar `nexo-demo-*-dlt-hold`; republicar al tema principal tras corregir (los consumidores deduplican en `processedEvents`).

## 8. Destrucción

```bash
make evidence                  # exporta inventario/outputs no sensibles
make destroy                   # gcp-run → azure → gcp-base → aws (conserva el backend)
```

El bucket de custodia tiene **retención de demo de 1 día sin lock**: si `destroy` falla en ese bucket, esperar a que venza la retención y repetir `bash scripts/tf.sh gcp-base destroy`. El backend se elimina manualmente al final (vaciar versiones y borrar el bucket) si ya no se necesita.
