# 12 · Historial de implementación del MVP hasta V4.1 y pasos seguidos

> **Alcance de este documento.** Reconstruye la secuencia de trabajo del MVP anterior a partir del contexto del
> proyecto (notas de las sesiones de trabajo del equipo) y de los artefactos finales entregados (SPECIFICATION v2.0 y
> Draw.io V3). El código fuente del repositorio `mvp-matricula-v3`/V4.1 **no fue parte de los artefactos adjuntos**, por
> lo que los detalles de implementación de esa versión que no figuran aquí no se afirman. Las lecciones aprendidas
> se convirtieron en decisiones explícitas del v5 (columna derecha). Los nombres de etapa y las fechas marcadas
> "aprox." son referenciales.

## 1. Línea de tiempo

| Fecha (2026) | Hito / versión | Pasos realizados | Resultado / problema | Cómo lo resuelve v5 |
|---|---|---|---|---|
| 24-nov · 29-nov · 06-dic | Entregas del Proyecto Integrador (AE, Arquitectura de Solución, Implementación) | TOGAF ADM, requerimientos, C4/ADR, elección de **Alternativa A: core serverless en AWS** | Se fija el alcance del MVP en la SPEC v2.0 y la arquitectura física TO BE V3 | Mismo alcance (F01–F11) y nombres del Draw.io en dashboard e IaC |
| dic (aprox.) | Etapa inicial | Despliegue planteado con **shell scripts** | Poco reproducible, sin plan/estado | Terraform por stack + pipeline (CI siempre, CD con aprobación) |
| dic (aprox.) | Etapa pipeline | Repositorio conectado a **GitHub Codespaces**; pipeline **GitHub Actions + Terraform** | Necesidad de validar accesos antes de desplegar | `make preflight` por nube con reportes JSON |
| dic (aprox.) | **Preflight por nube** (separado del MVP) | Scripts de verificación AWS, Azure y GCP; resultados compartidos con el equipo antes de ajustar el MVP | AWS resultó ser **AWS Academy Learner Lab** (rol `voclabs`, `LabRole`, sin creación de roles/usuarios IAM, crédito US$50) | `preflight/aws.sh` detecta Academy y lo declara incompatible (un rol por función); preflight GCP con `testIamPermissions` real |
| dic (aprox.) | Etapa de mejoras para la exposición | Pantallas por rol (**estudiante, operaciones, mesa de ayuda**), **cupos en tiempo real**, **pago más realista**, **panel de la SAGA y métricas**, mejor diseño visual | Mejor demostración funcional | Vistas por rol (Student, Tutor, Auditor, Administrator/Operaciones, HelpDesk), polling de cupos, pago en **Azure real** con webhook HMAC, Cloud Operations Dashboard |
| 10-dic | Cambio de cuenta AWS | Se abandona la cuenta de estudiante; **destroy** de lo desplegado y redespliegue desde cero con cuenta AWS personal con administrador en el repo `mvp-matricula-v3` | Recursos huérfanos y estado inconsistente al migrar | Backend S3 separado (bootstrap) + `make destroy` en orden inverso + inventario por etiquetas |
| 11-dic | **MVP V4** | **Login por alumno**, **matrícula de uno o más cursos con un solo cobro**, **horario con cruces**; mismas cuentas de Azure y GCP (sólo AWS nueva) | Exposición del grupo esa semana | Incorporado: IdP RS256 por cuenta ficticia, carrito 1..6 secciones con importe calculado en backend, validación de cruces en Core mock + vista de horario |
| 11-dic | Cuenta AWS "nueva experiencia" | Se crea con **proyectos/Builder ID**; se cierra por sus restricciones | Experiencia "Sign up for AWS (new)" limita servicios/funciones y opera por proyectos | Diseño compatible con **cuenta clásica Free Tier** (todos los servicios usados están en la lista del Free plan) |
| 11-dic | **MVP V4.1** | Cuenta AWS clásica con usuario root + **usuario IAM `admin-terraform`**; correcciones progresivas sobre V4 | Base para esta versión | Preflight advierte uso de root; scripts esperan usuario IAM; OIDC para Actions opcional |

## 2. Pasos de implementación que siguió el MVP (procedimiento consolidado)

1. **Análisis del caso** (4a/4b) → tres iniciativas (I-01, I-02, I-03) y riesgos priorizados.
2. **Arquitectura TO BE V3** (Draw.io) con matriz de conectores de continuidad.
3. **Especificación MVP v2.0**: funcionalidades, contratos, reglas, patrones, aceptación, FinOps.
4. **Preparación del entorno**: repositorio GitHub + Codespaces; CLIs de AWS, Azure y GCP.
5. **Preflight por nube** y revisión de resultados con el equipo.
6. **Despliegue con Terraform** desde pipeline de GitHub Actions (reemplazando scripts manuales).
7. **Incremento I-01** (oferta CQRS, SAGA con pago y recuperación) y panel de SAGA/métricas.
8. **Mejoras de UX por rol** para la exposición.
9. **Migración de cuenta AWS** (Academy → personal → clásica con IAM) con destroy y redespliegue limpio.
10. **V4/V4.1**: login por alumno, multi-curso con cobro único, horario con cruces; correcciones.

## 3. Lecciones aprendidas → decisiones v5

| Lección | Decisión v5 |
|---|---|
| Asumir permisos produjo retrabajo (Academy, cuenta nueva) | Preflight obligatorio + matriz de viabilidad + flags por capacidad + alternativas |
| Cambiar de cuenta dejó estado/recursos huérfanos | Estado remoto separado por stack, destroy ordenado, etiquetas obligatorias e inventario |
| Shell scripts no daban trazabilidad | Terraform + Conftest + plan revisado + CI/CD con aprobación |
| Azure sólo como "mock en AWS" no demostraba multinube real con Azure | Pagos Digitales y Atención y Reclamos desplegados en el RG de Azure |
| Dependencias circulares entre nubes obligaban a varios applies | Convenciones deterministas de nombres/URLs + `terraform_remote_state` |
| Cupos/estado en UI podían parecer simulados | Dashboard sólo con hitos observados (DynamoDB + Cloud Logging), sin animaciones |

## 4. Qué cambia de V4.1 a v5 (resumen)

- Proyecto nuevo desde cero, estructurado por nube y por capa (código, IaC, contratos, políticas, pruebas, docs).
- Tres nubes con rol propio; federación de identidad en **ambos sentidos** sin claves.
- Contratos verificados automáticamente contra la IaC desplegable.
- Evidencia reproducible (`make acceptance`, `make evidence`).
