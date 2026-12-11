# 05 · Controles de seguridad

## 1. Identidad de usuarios

| Aspecto | Implementación |
|---|---|
| Modo | `AUTH_MODE=mock` (contingencia de SPEC §9): IdP propio con **RS256**, clave privada sólo en Secrets Manager, JWKS público, `exp` 10 min, `iss`/`aud` propios. La UI muestra un banner: *no es Microsoft Entra ID* |
| Emisión | Sólo para cuentas ficticias predefinidas (`fixtures/seed.json`); el rol sale de la cuenta, **nunca** del request. Contraseña de demo aleatoria (Terraform) recuperable con `make credentials`; limitación de intentos (5/5 min) |
| Validación | Lambda Authorizer valida firma, `alg=RS256`, `kid`, `iss`, `aud`, `exp`, `nbf` y **rol por ruta** (`ROUTE_ROLES`); acepta un único issuer configurado |
| Autorización por recurso | Student sólo sus solicitudes (404 a terceros); Tutor sólo `scope_students`; Auditor sólo su ámbito; Administrator opera demo sin acceso implícito a evidencias; HelpDesk sólo lectura y sin enlaces técnicos |
| Modo Entra (si hay permisos) | `auth_mode="entra"`, `entra_issuer`, `entra_audience`, `entra_jwks_json` en `aws.tfvars`; App Registration SPA (PKCE) + API con roles `Student/Tutor/Auditor/Administrator/HelpDesk`; adaptador `frontend/js/auth.js` con MSAL. **No se afirma aprovisionamiento por IaC si no ocurrió** |

## 2. Identidad de servicios (sin claves de larga vida)

| Flujo | Mecanismo | Restricción |
|---|---|---|
| Lambda → Pub/Sub, Cloud Run, Cloud Logging | WIF AWS→GCP + impersonación de SA dedicada | `attribute_condition` limita a 3 roles Lambda exactos; cada SA con un único permiso de recurso |
| Cloud Run Jobs → AWS mocks | OIDC Google → `AssumeRoleWithWebIdentity` | Condiciones `aud`/`oaud`/`sub` = SA de jobs; política sólo `execute-api:Invoke GET /mock/*` |
| Pub/Sub push → Cloud Run | OIDC con SA `nx-push`; `run.invoker` sólo sobre los 2 suscriptores | La app verifica además el `email` del token |
| Integración AWS → Cloud Run | ID token con audiencia = URL del servicio; contexto delegado (`X-Nexo-Delegated-Context`) | Cloud Run rechaza llamadores distintos a `nx-aws-integration`; el contexto no proviene del navegador |
| Lambdas internas | Lambda Invoke (IAM) para API Académica / API Pagos; SigV4 para `/mock/*` | Un rol IAM por función con acciones y ARN exactos |
| AWS ↔ Azure | API key (aleatoria, rotada por `terraform apply -replace`) / HMAC SHA-256 + timestamp ±300 s | Webhook responde 202 sólo tras encolar; clave de integración GCP sólo lectura |

**Prohibido por política (Conftest):** `google_service_account_key`, invocación `allUsers`, buckets públicos, colas sin cifrado/DLQ, Lambdas sin X-Ray.

## 3. Datos y secretos

- Cifrado en reposo por defecto en todos los servicios (DynamoDB SSE, SQS SSE-SQS, S3 SSE-S3, GCS/Firestore Google-managed, Azure Storage). TLS obligatorio (políticas S3 `aws:SecureTransport`, App Service `https_only`, TLS 1.2).
- **taskToken** de Step Functions en tabla `correlation` separada de lecturas del portal; nunca en logs (`include_execution_data=false`, redacción en `obs.py`) ni en eventos (`events._assert_clean`).
- Logs sin datos personales reales (todo es ficticio) y sin cuerpos de request (`data_trace_enabled=false`).
- Evidencias: buckets privados con acceso uniforme, objetos inmutables por convención y `ifGenerationMatch=0`, retención sin lock, descarga sólo tras `VERIFIED` con URL firmada de 5 min; prueba negativa sobre **copia** alterada.
- Estado de Terraform en S3 cifrado, versionado y privado; contiene secretos generados → acceso restringido al equipo.

## 4. Superficie de red

- Sin VPC ni endpoints privados (MVP-ADR-01): **API regional compartida** con autorización en todas las rutas de usuario, HMAC en webhook, IAM en `/mock/*`, throttling 20 rps/40 burst y CloudFront delante de la SPA y del API (mismo origen, sin CORS abierto).
- Cloud Run con `INGRESS_TRAFFIC_ALL` **pero** sólo invocable con ID token IAM válido (sin `allUsers`).
- CSP estricta en la SPA (`default-src 'self'`), contenido dinámico insertado con `textContent`.

## 5. Modelo de amenazas resumido (STRIDE)

| Amenaza | Control |
|---|---|
| Suplantación de usuario | JWT RS256 + rol por ruta + rate limit de login |
| Suplantación de webhook | HMAC + ventana temporal + validación de importe/moneda/orden |
| Manipulación de importes | Importe calculado en backend desde el Core; Azure rechaza mismo `paymentOrderId` con otro importe |
| Doble cobro | Idempotency-Key + ETag en Azure + máquina de estados condicionada |
| Repudio | Auditoría Firestore (intervenciones, verificaciones, descargas) y timeline con correlationId |
| Fuga de datos | Ámbito por recurso, 404 a terceros, buckets privados, sin claves exportables |
| DoS / costo | Throttling, concurrencia máxima, `max_instances`, budgets |
| Elevación de privilegios | Roles por función, SA por responsabilidad, condición WIF por rol exacto |
