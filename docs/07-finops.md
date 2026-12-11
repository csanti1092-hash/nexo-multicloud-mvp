# 07 · FinOps: estimación mensual, etiquetas y presupuestos

## 1. Etiquetas / labels

`project=nexo-global`, `environment=demo`, `initiative=i01|i02|i03|shared`, `cost_center=utech`, `managed_by=terraform`, `owner=architecture-team`.

- AWS: `default_tags` del provider + `initiative` explícito por recurso.
- GCP: `default_labels` del provider + `initiative` en recursos compatibles (no son Resource Manager tags).
- Azure: `tags` en cada recurso del RG.
- Conftest bloquea recursos AWS etiquetables sin las etiquetas obligatorias y recursos GCP sin `project`.
- **Excepciones** (no etiquetables o etiqueta heredada): event source mappings, permisos Lambda, políticas IAM inline, suscripciones IAM de GCP; se asocian por prefijo `nexo-demo-` y por state.

## 2. Estimación preliminar (1 mes de demo, sin free tier/créditos/impuestos)

Supuestos de SPEC §13 (1 000 matrículas, 100 k llamadas API, 300 k invocaciones, etc.). **No es una cotización**; reemplazar con métricas del despliegue y capturas de las calculadoras oficiales antes de la defensa.

| Nube | Rubros principales | USD/mes |
|---|---|---:|
| AWS | Lambda 0.81 · Step Functions 0.75 · API GW 0.35 · SQS/EventBridge 0.15 · DynamoDB 1.50 · S3/CloudFront 1.00 · CloudWatch/X-Ray 5.00 · Secrets Manager/otros 3.00 | **12.56** |
| GCP | Cloud Run 0.80 · Pub/Sub 0.08 · Firestore 1.00 · Storage 1.00 · Scheduler 0.30 · Logging/Trace 4.00 · Artifact Registry/egreso 3.00 | **10.18** |
| Azure | App Service **F1 0.00** · Storage Table 0.20 · Log Analytics/App Insights (tope 0.1 GB/día) 0.80 | **1.00** |
| **Total** | | **23.74** (≈ **30.86** con 30% de contingencia) |

Notas:
- Con **B1** en Azure (si la cuota F1 está agotada) sumar ≈ US$13/mes.
- En la cuenta AWS Free plan, el consumo se descuenta de los créditos; el Free plan no cobra hasta pasar a Paid.
- Cloud Scheduler: los 3 primeros jobs por cuenta de facturación suelen estar dentro del nivel gratuito (validar).
- Excluido: VPN/NAT, WAF, dominios, licencias SaaS, BigQuery histórico, cargas productivas.

Fuentes oficiales: calculator.aws, cloud.google.com/products/calculator, azure.microsoft.com/pricing/calculator y las páginas de precios de cada servicio (lista completa en SPEC §13).

## 3. Presupuestos y controles

| Nube | Presupuesto | Estado esperado | Si no hay permiso |
|---|---|---|---|
| AWS | `aws_budgets_budget` US$20/mes, alertas 50/80% real y 100% pronóstico | Configurado (usuario admin) | Declarar excepción en AC23 |
| GCP | US$20 (propuesto) | **Requiere `billing.budgets.create` en la cuenta de facturación** del proyecto compartido: normalmente no disponible para el alumno | Bloqueo explícito; solicitar al admin |
| Azure | `azurerm_consumption_budget_resource_group` US$10, alertas 50/80/100% | Si hay `budget_emails` y permiso Consumption | Bloqueo explícito |

**Un presupuesto no es un tope.** Los límites efectivos son: throttling del API, `maximum_concurrency` de SQS, `max_instances` de Cloud Run, F1 sin escalado, retenciones cortas y `make destroy`.

El panel FinOps del dashboard muestra estimación, presupuestos AWS con real/pronóstico (latencia ~24 h) y el estado declarado de GCP/Azure; **nunca equipara estimación con factura**.
