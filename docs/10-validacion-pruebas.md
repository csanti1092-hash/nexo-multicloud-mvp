# 10 · Validación y pruebas

## 1. Pirámide de pruebas

| Nivel | Herramienta | Sin nube | Qué cubre |
|---|---|---|---|
| Unitarias + integración local | pytest + **moto** (DynamoDB) | ✔ | Core mock (elegibilidad, cruces, deuda, último cupo, all-or-nothing, escenarios), transiciones condicionadas + outbox atómico, idempotencia, JWT RS256 (interoperable con `cryptography`), authorizer, HMAC, subject token WIF (idéntico a botocore SigV4), riesgo/identidad/versión/completitud GCP, libro de pagos Azure (un solo cobro, reversa idempotente, auth) |
| Contrato | pytest + jsonschema | ✔ | Ejemplos y eventos generados por código vs JSON Schema; **rutas OpenAPI = rutas desplegadas en Terraform**; authorizer cubre toda ruta JWT |
| Políticas IaC | Conftest | ✔ | Etiquetas, cifrado, DLQ, X-Ray, sin `allUsers`, sin claves SA, buckets privados, sin lock, costos (min 0, sin NAT/VPN) |
| Smoke E2E | `tests/e2e/smoke.py` | ✖ | Roles, oferta, matrícula feliz multi-curso (AWS+Azure), E360 y evidencias (GCP vía WIF) |
| Aceptación E2E | `tests/e2e/acceptance.py` | ✖ | AC01–AC25 con evidencia JSON (PASS/FAIL, commit, correlationId, duración) |
| Drift | `make drift` | ✖ | AC24: segundo plan sin cambios |

Resultado actual en CI/local: **42 pruebas PASS**, ruff sin hallazgos, Conftest 16/16 en fixture bueno y 9 violaciones detectadas en el malo.

## 2. Matriz de criterios de aceptación

| AC | Cómo se verifica | Tipo |
|---|---|---|
| AC01 | `core_down` + 10 consultas: 200, `asOf`, contador `core-calls` sin cambio | E2E automático |
| AC02 | Matrícula multi-curso, pago, `ENROLLED`, `paymentCount=1` | E2E automático |
| AC03 | `duplicate_webhook` + pago repetido misma clave; misma clave/otro payload → 409; hito "webhook (duplicado)" | E2E automático + unit (Azure, idempotencia) |
| AC04 | `transient`: ≥ 2 errores del Core en timeline, `PENDING_REGISTRATION` visto, `ENROLLED` | E2E automático + unit |
| AC05 | `lost_response` → `ENROLLED` sin doble registro; `uncertain` → `MANUAL_REVIEW` (`--slow`) | E2E automático + unit |
| AC06 | `definitive` → `REFUNDED`, cupo restaurado | E2E automático |
| AC07 | Otro alumno → 404; Admin ve timeline | E2E automático |
| AC08 | Vista CQRS = cupos del Core; upserts LMS > 0 | E2E automático |
| AC09 | Timeline con `gcp.pubsub-e360` y `gcp.identity-quality` (Cloud Logging) | E2E automático |
| AC10–AC12 | NX-001: señal LMS = 9 (evento viejo ignorado), ALTO 100, 403 a tutor no asignado, intervención OPEN | E2E automático + unit |
| AC13–AC17 | Expediente, VERIFIED, copia alterada MISMATCH, descarga ≤ 300 s, 403 sin ámbito | E2E automático |
| AC18 | `relay_failure` + reentrega del stream / runbook de outbox | Prueba técnica guiada (panel) |
| AC19 | Lote > concurrencia (2) observable en métricas de colas; mensaje venenoso → DLQ/DLT | Prueba técnica guiada |
| AC20 | Token inválido/ausente 401, rol no permitido 403 | E2E automático + unit |
| AC21 | Spans X-Ray y Cloud Trace con `correlationId` enlazable | Evidencia manual (enlaces del dashboard) |
| AC22 | Dashboard muestra nodos/aristas observados, timestamps y enlaces | Ensayo |
| AC23 | Inventario etiquetado, presupuestos o bloqueo declarado, estimación | `make evidence` + panel FinOps |
| AC24 | Pipeline reproducible + drift | `make deploy` / `deploy.yml` + `make drift` |
| AC25 | Deuda bloqueante 422; dos alumnos por el último cupo → uno reserva, otro `REJECTED NO_SEATS`, cupo 0 | E2E automático + unit |
| AC26 | Demo completa ≤ 300 s con fixtures nuevos | Ensayo cronometrado (guion) |

## 3. Evidencia

`make acceptance` y `make evidence` generan JSON sin secretos en `evidence/`. Revise antes de publicar (están en `.gitignore` por defecto). Registre en la defensa: fecha, commit, ambiente, correlationId y responsable.
