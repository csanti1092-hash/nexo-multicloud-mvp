# 13 · Registro de diferencias MVP vs TO BE / especificación

| # | Elemento TO BE / SPEC | En el MVP v5 | Motivo | Riesgo y mitigación | ADR |
|---|---|---|---|---|---|
| D1 | API Gateway privado + VPC Endpoint para integración | API regional compartida; integración por IAM (Lambda Invoke / SigV4) | Sin red corporativa; costo | Superficie pública: authorizer, HMAC, IAM, throttling | MVP-ADR-01 |
| D2 | Microsoft Entra ID | IdP mock RS256 (`AUTH_MODE=mock`), declarado en UI | Sin permisos de directorio verificados | No usar en producción; adaptador listo para Entra | ADR-004 |
| D3 | Azure Pagos "no se despliega" (SPEC) | **Sí se despliega** en Azure como mock con estado (libro, idempotencia, reversas, webhook) | Draw.io lo ubica en Azure; encargo exige Azure | Contingencia `aws-mock` | ADR-002 |
| D4 | Atención y Reclamos (Azure) | App Service Azure (mismo app de pagos, rutas separadas) | Economía de recursos (F1) | Separación lógica por rutas y API keys | ADR-002 |
| D5 | Cloud Run E360 con JWT de usuario (público) | Sólo vía Integración GCP (IAM); sin `allUsers` | Políticas de organización; menor superficie | Latencia adicional mínima | ADR-006 |
| D6 | Reserved concurrency de Lambda | `maximum_concurrency` del event source mapping | Cuenta nueva con límite 10 | Igual efecto de nivelación | ADR-008 |
| D7 | ADOT/OTel en Lambda | X-Ray nativo + `traceparent` W3C propio; capa ADOT opcional | ARN de capa variable; peso | Trazas reales en X-Ray igualmente | ADR-009 |
| D8 | Sync Académica, SQS Sync, Checkpoint | Fuera; actualización por eventos de matrícula y snapshots | SPEC lo permite (MVP-ADR-04) | — | — |
| D9 | BigQuery histórico | Históricos sintéticos en el perfil | SPEC lo permite | No se promete analítica histórica | — |
| D10 | Route 53, ACM, WAF | Dominio CloudFront por defecto, sin WAF | Costo/alcance | Throttling + auth | — |
| D11 | SNS Notificaciones | Fuera (SNS sólo para alarmas opcionales) | No necesario en demo | — | — |
| D12 | Site-to-Site VPN / Core on-prem | Core Académico/Financiero como mocks con estado | No hay datacenter | — | — |
| D13 | Managed Identity + RBAC en Azure | Connection string en app settings | Contributor no asigna roles | Secreto sólo en app settings/state cifrado | ADR-005 |
| D14 | Presupuesto GCP | Bloqueo declarado si no hay permiso de facturación | Proyecto compartido | Controles de cuota/escala | — |
| D15 | Nota oficial vía Core para I-03 | Implementado (relación funcional adicional al dibujo) | SPEC MVP-ADR-05 | — | — |
| D16 | Roles de la SPEC (4) | + **HelpDesk** (Mesa de Ayuda) de V4 | Continuidad de la exposición V4 | Sólo lectura | — |
| D17 | Matrícula de una sección (ejemplo SPEC) | 1..6 secciones con un solo cobro y horario con cruces (V4) | Continuidad V4 | Reglas en Core mock | — |
| D18 | Dashboard consulta Cloud Trace vía WIF | Consulta **Cloud Logging** (hitos con traceId) vía WIF; enlaces a Cloud Trace | Menos permisos (logging.viewer) | Trazas enlazables por traceId | ADR-010 |
