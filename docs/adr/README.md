# Registro de decisiones de arquitectura (ADR) del MVP v5

| ADR | Decisión |
|---|---|
| [ADR-001](ADR-001.md) | Tres nubes con responsabilidades separadas |
| [ADR-002](ADR-002.md) | Azure Pagos Digitales desplegado (mock con estado) y contingencia aws-mock |
| [ADR-003](ADR-003.md) | Convenciones deterministas + remote state para romper dependencias circulares |
| [ADR-004](ADR-004.md) | AUTH_MODE=mock con IdP RS256 propio |
| [ADR-005](ADR-005.md) | Connection string en Azure en lugar de Managed Identity + RBAC |
| [ADR-006](ADR-006.md) | Ningún Cloud Run público; acceso de usuario vía Integración GCP (IAM) |
| [ADR-007](ADR-007.md) | Clave de integración GCP→Azure como variable de entorno del Job |
| [ADR-008](ADR-008.md) | Load leveling con maximum_concurrency de SQS |
| [ADR-009](ADR-009.md) | X-Ray nativo + W3C traceparent; ADOT opcional |
| [ADR-010](ADR-010.md) | Dashboard combina timeline DynamoDB y Cloud Logging por WIF |

MVP-ADR-01..05 de la especificación siguen vigentes (ver SPECIFICATION.md §17).
