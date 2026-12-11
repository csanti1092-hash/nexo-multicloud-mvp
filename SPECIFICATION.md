# Universidad Nexo Global — Especificación funcional y técnica del MVP

**Grupo 4 · Hito 4: TO BE — Implementación · Alternativa A (serverless-first)**  
**Versión:** 2.0 — alcance acordado; parámetros y contratos técnicos propuestos como línea base del desarrollo.  
**Arquitectura de referencia:** `Universidad_Nexo_Global_Arquitectura_Fisica_TO_BE_v3.drawio`. No sustituye el diseño empresarial.  
**Duración de demostración:** 5 minutos. Datos exclusivamente ficticios.

## 1. Mandato y fuentes

El enunciado del Proyecto Integrador Final, Edición 2, p. 2, exige un prototipo o MVP basado en la solución recomendada, al menos dos nubes, al menos tres patrones de arquitectura, despliegue completamente con IaC y costos estimados mensuales por nube. Permite API mock para integraciones. El documento indica como fecha límite el 6 de diciembre, 23:59; confirmar con el docente cualquier reprogramación. Los cinco minutos son una restricción comunicada por el equipo, no un requisito textual del enunciado.

Fuentes internas: Caso 4a – Universidad Nexo Global, pp. 2–7 (objetivos y cadena de valor); Caso 4b – Anexo, pp. 1–4 (tres riesgos); arquitectura V3, pestañas 1 y 2. Los umbrales, endpoints, datos y políticas de demo definidos aquí son propuestas de implementación, no hechos del caso. SUP-01: Core Financiero independiente on-premises; SUP-02: Azure Pagos realiza conciliación, procesamiento, idempotencia y reversas. Ambos son supuestos acordados para el diseño, no confirmaciones del caso.

### 1.1 Trazabilidad estratégica

| Iniciativa | Evidencia AS IS | Objetivo estratégico del caso | Evidencia exigida en MVP |
|---|---|---|---|
| I-01 Matrícula Resiliente | 220 000 operaciones en tres semanas; 9 000 concurrentes; 2 100 pagos duplicados; 17 000 intentos fallidos; timeout después del pago; LMS batch (4a pp. 2,4; 4b pp. 1–2) | Matrícula de 42 a menos de 12 minutos; 99.9% en campañas; satisfacción digital de 68 a 85 | Consulta desacoplada del Core, cobro único, recuperación automática y actualización LMS por evento |
| I-02 Estudiante 360 | Identificadores diferentes en CRM, LMS, AWS y pagos; cargas tardías; 7 560 abandonos, 62% con señales detectables, solo 28% intervenidos antes de abandonar (4a p. 6; 4b pp. 2–3) | Deserción de 18% a 12%; vista integral para 95% de población | Perfil consolidado, matching verificable, señales de inactividad/deuda/retiro, cálculo de riesgo y acción del tutor |
| I-03 Evidencias Académicas | Grabaciones con expiración, rúbricas en M365, notas parciales LMS y oficiales Core, reclamos Azure, permisos heredados y retención indefinida de prospectos (4b pp. 3–4) | Fortalecer cumplimiento y seguridad de datos personales, académicos y financieros | Expediente con fuentes, hash, control de acceso, auditoría, política de retención y verificación negativa |
| Transversal | Integraciones dispersas y costos crecientes (4a pp. 2–3) | Reducir costos tecnológicos no optimizados en 18% | IaC reproducible, estimación mensual, telemetría y presupuesto |

Los objetivos porcentuales y tiempos empresariales son metas TO BE, **no resultados demostrados por una demo**. No afirmar que se alcanzaron, ni que se soportan 9 000 usuarios, sin medición específica. Automatizar 70% de trámites no es alcance de estas tres iniciativas.

## 2. Alcance acordado y estrategia

Construir una SPA de demostración con tres vistas (Estudiante, Tutor, Auditor/Administrador) y un panel técnico de escenarios. Un estudiante ficticio `NX-001` es el hilo conductor. AWS y GCP ejecutan realmente los patrones; los sistemas corporativos son mocks con estado persistente y contratos HTTP, no respuestas inventadas en la interfaz. Preparar datos iniciales antes de exponer. No construir un ERP, aplicación móvil nativa, portal de admisión completo, ML, chatbot, multirregión o VPN real contra un datacenter inexistente. No crear una segunda solución distinta a la V3.

### 2.1 Funcionalidades obligatorias del MVP

| ID | Funcionalidad | Problema | Componentes de referencia | Aceptación |
|---|---|---|---|---|
| F01 | Consulta de cursos, horarios, cupos | Refrescos saturan Core | API pública, Oferta Académica, Vista Oferta DynamoDB | AC01 |
| F02 | Selección, validación de prerrequisitos/deuda, reserva, pago, matrícula | Cupos inconsistentes y duplicidad | Inicio SAGA, Step Functions, Gestión Reservas/Pagos/Matrícula, API Académica/Pagos, mocks | AC02, AC03 |
| F03 | Simular timeout después del pago | Pagado no matriculado | Panel demo, Core mock, SQS Registro | AC04 |
| F04 | Recuperación automática sin nuevo cobro; compensación ante rechazo definitivo | Inconsistencias y pagos huérfanos | Procesador Registro, SQS Resultado, SAGA, Azure mock | AC04–AC06 |
| F05 | Estado y trazabilidad de solicitud; actualización LMS | Incertidumbre y soporte manual; batch tardío | Consulta SAGA, Trazabilidad, EventBridge, SQS LMS | AC07, AC08 |
| F06 | Sincronización AWS→GCP e ingesta de señales externas | Cargas tardías y fragmentación | Relay Outbox, EventBridge, SQS GCP, Publicador GCP WIF, Pub/Sub, Job Ingesta, Identidad y Calidad | AC09, AC10 |
| F07 | Perfil integral por código canónico | IDs distintos y datos dispersos | API Estudiante 360, Firestore | AC10 |
| F08 | Evaluación de riesgo explicable | Detección tardía | Motor de Riesgo, Cloud Scheduler, Firestore | AC11 |
| F09 | Registrar y consultar intervención | Tutor recibe señales tarde | API Estudiante 360, Firestore | AC12 |
| F10 | Recolectar, catalogar y custodiar evidencias | Pérdida y dispersión | Job Recolección, Storage temporal, Pub/Sub Evidencias, Validación y Custodia, Storage custodia, Firestore | AC13, AC14 |
| F11 | Buscar expediente, verificar integridad y controlar acceso | Auditoría difícil, permisos excesivos | API Evidencias, Integración GCP WIF, catálogo, auditoría | AC15–AC17 |

Prioridad de construcción: primero F01–F05 (riesgo crítico), después F06–F09, finalmente F10–F11. Todos son obligatorios para el alcance acordado; solo algunos se ejecutan en vivo. Las alternativas negativas restantes se acreditan con pruebas reproducibles. No añadir funcionalidades fuera de esta tabla sin acuerdo del equipo.

## 3. Arquitectura del prototipo y decisiones de reducción

| Capa | Implementación real mínima | Simulación / diferencia frente a producción |
|---|---|---|
| 1 | SPA S3 privado + CloudFront OAC, HTTPS nativo | Una SPA con vistas; no app nativa ni portal corporativo separado, DNS/ACM personalizado opcional |
| 2 | API Gateway REST, Lambda Authorizer para rutas de usuario; endpoints Cloud Run nativos; IAM para servicios GCP | API administrativa/integración puede compartir gateway regional de demo con rutas y autorización diferenciadas; integración interna usa IAM SigV4 si se expone como API. No fingir private API/VPN corporativa ni que el endpoint es un recurso Cloud Run adicional |
| 3 AWS | Lambdas Oferta, Inicio/Consulta, Reservas, Pagos, Matrícula, Relay, Proyector, Trazabilidad, Callback; Step Functions Standard; DynamoDB con Streams; EventBridge | Agrupar handlers en paquetes comunes para reducir esfuerzo, manteniendo funciones y responsabilidades separadas; notificaciones SNS opcionales, no necesarias para demo |
| 3 GCP | Cinco Cloud Run Services (API Estudiante 360, Identidad y Calidad, Motor de Riesgo, API Evidencias, Validación y Custodia), Firestore, Cloud Scheduler | BigQuery histórico existente no se despliega en MVP: históricos sintéticos en perfil; no prometer analítica histórica real |
| 4 AWS | SQS Registro, Resultado, Confirmación, CQRS, Trazabilidad, Callback, LMS, GCP y respectivas DLQ; Lambdas Webhook, API Académica, API Pagos, Procesador Registro, Integración LMS, Publicador GCP WIF, Integración GCP WIF | Sync Académica, SQS Sync y checkpoint son extensión de arquitectura empresarial; para MVP la actualización se origina en eventos de matrícula y snapshots de fuentes; no desplegar VPN ni Core físico |
| 4 GCP | Pub/Sub dos tópicos con suscripciones push autenticadas, DLT, dos Cloud Run Jobs, Cloud Scheduler, bucket temporal | Recolección de APIs mock; botones de demo disparan jobs vía API controlada, no conceden rol amplio al navegador |
| 5 | API mock AWS Lambda/API Gateway o una función con rutas aisladas y DynamoDB para estado | Core Académico, Financiero, Azure Pagos, LMS, Salesforce, Atención, Bolsa laboral, Encuestas, Proctoring, M365; Azure Pagos no se despliega; Entra ID real se usa si hay permisos, sin sustituir AWS ni GCP |
| 6 | Terraform, IAM, WIF AWS→GCP, CloudWatch, Cloud Logging, métricas, presupuestos, trazas OTel/correlationId | Entra ID si tenant disponible; alternativa explícita de demo: proveedor mock OIDC/JWT firmado con roles, restringido a demo; nunca presentar autenticación simulada como Entra real. X-Ray y Cloud Trace obligatorios para evidencia de telemetría real |

**Prioridad técnica:** no eliminar Step Functions, DynamoDB CQRS/Streams, EventBridge, SQS, Pub/Sub, Cloud Run, Firestore, Storage ni WIF para ahorrar tiempo: son parte de la evidencia. Si se omite un componente de producción, registrarlo como diferencia MVP/TO BE. La simplificación de endpoints privados y autenticación es una decisión propuesta exclusivamente para demo, no aprobada para producción. Usar rutas API de integración con IAM, no un endpoint mock público sin control. Los cinco servicios Cloud Run pueden usar una imagen común con entrypoints separados. Los dos Jobs son recursos distintos. No construir otros servicios GCP solo por los candados del dibujo.

### 3.1 Patrones que deben demostrarse realmente

| Patrón | Implementación | Evidencia |
|---|---|---|
| CQRS | Vista Oferta DynamoDB separada del estado transaccional; proyección desde evento; consulta sin Core | Consulta durante indisponibilidad de Core y cambio de cupo tras evento |
| SAGA orquestada | Step Functions Standard, tareas, callback con token, estado persistente y compensación | Historial de ejecución: pago confirmado, fallo transitorio, reintento/confirmación; ejecución negativa con reversa |
| EDA | DynamoDB Streams→Relay→EventBridge→SQS→Publicador→Pub/Sub→Cloud Run | Mismo eventId/correlationId en dos nubes, proyección LMS y perfil; entrega duplicada sin efectos adicionales |
| Outbox (soporte) | TransactWriteItems de estado + registro outbox; Streams consume INSERT de outbox | Evento persistido aunque falle publicación; retry con deduplicación |
| Resiliencia (soporte) | Backoff, DLQ, idempotencia persistente, controles de concurrencia | Pruebas negativas y métricas |

## 4. UX y reglas de negocio

### Pantallas

- **Estudiante / matrícula:** cursos con cupos, horarios, botón validar/reservar/pagar, identificador de solicitud, estado y un contador de cobros del escenario (solo panel técnico), historial de hitos. Deshabilitar doble clic pero la protección real está en backend. Si `PENDING_REGISTRATION`, texto: «Pago confirmado. Matrícula en procesamiento. No vuelva a pagar».
- **Tutor / Estudiante 360:** buscador NX-001, datos académicos, matrícula, deuda, días sin LMS, solicitud de retiro, bienestar/intervención, empleabilidad si disponible; fuente y timestamp de cada señal; riesgo con factores y botón registrar intervención. No mostrar datos de otros estudiantes fuera del ámbito autorizado.
- **Auditor / Evidencias:** expediente por estudiante, curso y evaluación; filas de actividad/intento, rúbrica, supervisión, nota parcial, nota oficial y reclamo; origen, fecha, hash, estado y resultado de verificación; auditoría. Descargar solo con permiso y URL temporal.
- **Administrador / Demo:** estado de mocks, inyectar timeout transitorio/definitivo, duplicar mensaje de pago, restaurar datos de prueba, ejecutar ingesta/recolección/riesgo y ver timeline correlacionado. Acceso restringido; no existir en producción. Nunca mostrar tokens, DNI real o secretos.

### I-01 reglas

1. Core mock es autoridad de cupos, prerrequisitos, reserva y matrícula. Core Financiero mock es autoridad de deuda; Azure mock es autoridad de pago/conciliación. Vista CQRS es eventualmente consistente, no garantiza cupos.
2. Validación al iniciar y antes de reservar. Reserva atómica all-or-nothing para secciones solicitadas, sin cupo negativo; TTL de ejemplo 120 s antes del pago. Tras pago confirmado, proteger la reserva hasta resolución; no liberar por TTL mientras el resultado académico sea incierto. Expiración implementada con comprobación explícita, no confiar en eliminación TTL asíncrona de DynamoDB. Los tiempos de demo se escalan, no son SLA productivo.
3. Identificador `requestId` único por intento lógico y `Idempotency-Key` por operación. Mismo key + mismo payload devuelve resultado anterior; mismo key + distinto payload devuelve 409. Proteger con escritura condicional y hash del payload; persistir antes de responder. Azure mock solo una transacción efectiva por `paymentOrderId`; callbacks duplicados no vuelven a cobrar.
4. Orden: validar→reservar→generar pago→confirmar pago→registrar matrícula→publicar confirmación. Si se pierde respuesta de pago o Core, consultar estado por ID antes de decidir repetir o compensar. Una respuesta 202 es aceptación, no confirmación de matrícula.
5. Estados: `RECEIVED`, `VALIDATED`, `RESERVED`, `PAYMENT_PENDING`, `PAID`, `PENDING_REGISTRATION`, `ENROLLED`, `COMPENSATING`, `REFUNDED`, `REJECTED`, `MANUAL_REVIEW`. Transiciones condicionadas a estado/version; una solicitud `ENROLLED` no retrocede por evento tardío. Si fallo definitivo confirmado sin registro, revertir pago y liberar reserva; si resultado incierto, `MANUAL_REVIEW`, no reversa automática a ciegas. No marcar `REFUNDED` sin confirmación del mock.
6. Reintentos transitorios acotados con backoff (demo 2, 4, 8 s más jitter; configurar visibilidad de SQS mayor al timeout de Lambda y redrive tras 5 recepciones). Errores de negocio permanentes no se reintentan como transitorios. SAGA conserva estado y recibe resultados mediante callback, no mediante polling ciego del navegador. DLQ tiene procedimiento de redrive controlado e idempotente. Evitar multiplicar retries en cada capa.
7. Pago: webhook público de ruta exclusiva autenticado por HMAC del cuerpo y timestamp de ejemplo ±300 s; validar orderId, importe y moneda. Confirmar recepción solo después de SQS durable. Azure mock conserva libro de pago y reversa y permite consulta; su conciliación bancaria no se duplica en AWS. AWS verifica consistencia matrícula/pago.

### I-02 reglas

1. Identidad canónica `studentId`; tabla de correspondencias con pares `source + externalId` únicos. Match por equivalencia preconfigurada y código confirmado; nunca fusionar por nombre solo. Si ambiguo, cuarentena y alerta de calidad, sin sobrescribir perfil. Datos ficticios, no DNI real.
2. Fuentes: matrícula Core vía AWS, deuda Core Financiero/pagos mock, LMS, Salesforce, Atención; bolsa laboral y encuestas pueden ingresar como fixtures por API mock (sin inventar API productiva). Bienestar/intervenciones en Firestore. Cada campo mantiene fuente, versión y fecha; evento viejo no reemplaza dato más reciente.
3. Motor determinístico propuesto: sin conexión LMS >=7 días +40; deuda vencida >0 +30; solicitud de retiro abierta +30. Riesgo ALTO >=60, MEDIO >=30 y <60, BAJO <30. Datos faltantes generan bandera `INCOMPLETE` y no equivalen a cero. Mostrar factores y no emitir decisiones académicas automáticas; tutor confirma acción humana. Reevaluar al cambiar señales y mediante Scheduler; intervalo demo configurable.
4. Intervención registra tutor, fecha, tipo, nota, estado `OPEN`/`DONE`; autorización y auditoría. No cambiar riesgo manualmente al registrar intervención; solo se recalcula con señales. No afirmar reducción real de deserción.

### I-03 reglas

1. Expediente por `studentId`, `courseId`, `assessmentId`, `attemptId`. Recoger LMS (actividad, intento, nota parcial), Proctoring (supervisión; archivo pequeño), M365 (rúbrica), Core (nota oficial a través de API mock), Atención (reclamo/comunicación). Si una pieza falta, estado `INCOMPLETE`, nunca simular expediente completo. Core como fuente de nota oficial se explicita en MVP: es una relación funcional adicional a documentar respecto al dibujo V3, no un nuevo servicio cloud.
2. Job descarga bytes antes de expiración de fuente, escribe bucket temporal privado y publica referencia, no bytes en Pub/Sub. Custodia lee objeto, valida hash esperado si existe, calcula SHA-256 sobre bytes originales, escribe objeto privado con nombre/version inmutable por convención y precondición de generación; guarda catálogo con hash, generación, fuente, timestamps y retención. Si el mock no ofrece hash de origen, hash calculado demuestra integridad desde ingesta, no autenticidad previa. ACK solo tras persistir catálogo y objeto. Si falla entre ambos, retry idempotente reconcilia objeto existente.
3. Bucket de custodia con acceso uniforme y retención configurable de demo (p.ej. 1 día, sin lock irreversible); temporales con lifecycle corto (p.ej. 1 día); logs sin datos personales. En producción plazos y política de eliminación/consentimiento se validan legalmente; no afirmar cumplimiento regulatorio integral. No almacenar prospectos reales ni resolver gobierno global de Salesforce en este MVP. Documentar control de acceso a evidencia y revocación; denegar rol no autorizado.
4. Verificación recalcula SHA-256 del objeto y compara con catálogo; discrepancia `MISMATCH`, genera auditoría y bloquea descarga. Prueba negativa con copia de prueba alterada, no modificar evidencia retenida. Hash no equivale a firma digital ni garantiza por sí solo cadena de custodia legal.

## 5. Diagramas de secuencia (Mermaid)

### DS-01 — F01: Consulta CQRS

```mermaid
sequenceDiagram
    autonumber
    actor E as Estudiante
    participant A as API Gateway / Authorizer
    participant L as Oferta Académica
    participant D as Vista Oferta DynamoDB
    E->>A: GET /offer?term=2027-I
    A->>A: Validar JWT y rol
    A->>L: Consultar oferta
    L->>D: Query por periodo
    D-->>L: Cursos, cupos, asOf
    L-->>A: 200 + vista
    A-->>E: Oferta con fecha de actualización
    Note over L,D: Sin consulta al Core; cupos referenciales
```

### DS-02 — F02–F05: SAGA, pago, fallo y recuperación

```mermaid
sequenceDiagram
    autonumber
    actor E as Estudiante
    participant A as API Gateway
    participant I as Inicio / Consulta SAGA
    participant D as Correlación / Estado DynamoDB
    participant S as Step Functions Standard
    participant R as Gestión Reservas
    participant P as Gestión Pagos
    participant M as Gestión Matrícula
    participant X as API Académica / API Pagos
    participant C as Core Académico y Financiero Mock
    participant Z as Azure Pagos Mock
    participant W as Webhook Pagos / SQS Confirmación
    participant Q as SQS Registro
    participant L as Procesador Registro
    participant T as SQS Resultado
    participant B as Outbox / EventBridge / Callback SAGA
    E->>A: POST /enrollments + Idempotency-Key
    A->>I: Validar rol y solicitud
    I->>D: Persistir requestId y deduplicar
    I->>S: StartExecution con nombre requestId
    I-->>E: 202 + requestId
    S->>R: Validar y reservar
    R->>X: Validar deuda y requisitos; reservar
    X->>C: Operaciones idempotentes
    C-->>R: Reserva confirmada vía API Académica
    S->>P: Crear orden y registrar taskToken
    P->>D: Guardar correlación pago/token
    P->>X: Crear orden idempotente
    X->>Z: POST /payments
    Z-->>X: Orden aceptada
    E->>A: POST /enrollments/{id}/pay
    A->>P: Confirmar pago simulado
    P->>X: Pagar orden existente
    X->>Z: Capturar pago
    Z->>A: POST /webhooks/payments firmado
    A->>W: Validar y persistir en cola
    W-->>Z: 202 después de enqueue
    W-->>P: Entrega confirmación
    P->>D: Transacción PAID + outbox
    D-->>B: Stream de outbox
    B->>S: SendTaskSuccess token de pago
    S->>M: Registrar matrícula con taskToken
    M->>D: Guardar token y PENDING_REGISTRATION
    M->>Q: Encolar comando registerId
    Q-->>L: Entrega con event source mapping
    L->>C: Registrar por interfaz Core mock
    alt Fallo temporal o resultado incierto
        C-->>L: Timeout / 503
        Note over E,D: PAID / PENDING_REGISTRATION; no nuevo pago
        loop Retry acotado con visibilidad y backoff
            Q-->>L: Reentrega
            L->>C: Consultar por registerId; si no existe, reintentar
        end
        C-->>L: Matrícula confirmada tras recuperación
        L->>T: Resultado ENROLLED
    else Éxito directo
        C-->>L: Matrícula confirmada
        L->>T: Resultado ENROLLED
    else Rechazo definitivo confirmado
        C-->>L: Rechazo sin registro
        L->>T: Resultado REJECTED
    end
    T-->>M: Resultado correlacionado
    M->>D: Estado + outbox atómico
    D-->>B: Stream de outbox
    B->>S: Callback de registro con resultado
    alt Confirmado
        Note over S,D: Estado ENROLLED ya persistido; cerrar ejecución
    else Rechazo definitivo
        S->>P: Revertir pago por orderId
        P->>X: Solicitar reversa idempotente
        X->>Z: POST /refunds
        Z-->>P: Reversa confirmada vía API Pagos
        S->>R: Liberar reserva vía API Académica
        R->>C: Liberación idempotente
        S->>P: Persistir cierre REFUNDED tras liberar reserva
    end
    E->>A: GET /enrollments/{requestId}
    A->>I: Consultar estado y autorización
    I->>D: Leer solicitud
    I-->>E: ENROLLED / REFUNDED / pendiente
```

Notas técnicas DS-02: las flechas de respuesta abreviadas a través de la API no implican bypass. Pago y registro usan `waitForTaskToken` con timeout de tarea y token cifrado/restringido; token nunca se entrega al cliente ni se registra en logs. La tarea registra token antes de enviar comando. Callback usa estado/version y tolera callback duplicado (si ejecución ya cerró, verificar y ACK). Si agotan reintentos y no hay certeza de registro, enviar DLQ y pasar a MANUAL_REVIEW mediante timeout/catch; no reversar a ciegas. Para que la demo no dependa de espera manual, el Core mock falla en las primeras 2 llamadas del requestId y se recupera después. El procesador accede al Core mock directamente por interfaz propia, como en C4; API Académica se usa para validaciones/reserva. En un MVP con registro vía API Académica documentar la simplificación. Inicio/consulta recupera `StartExecution` fallido mediante repetición idempotente del nombre; no dejar solicitud RECEIVED sin posibilidad de reanudación.

### DS-03 — F05–F06: Outbox, proyección y sincronización entre nubes

```mermaid
sequenceDiagram
    autonumber
    participant M as Gestión Matrícula
    participant D as Estado / Outbox DynamoDB
    participant R as Relay Outbox
    participant E as EventBridge
    participant Q as SQS CQRS
    participant P as Proyector CQRS
    participant V as Vista Oferta
    participant L as SQS LMS / Integración LMS
    participant LM as LMS Mock
    participant T as SQS Trazabilidad / Lambda
    participant G as SQS GCP / Publicador GCP
    participant W as Google STS / IAM Credentials
    participant U as Pub/Sub Estudiante 360
    participant C as Identidad y Calidad
    participant F as Firestore
    M->>D: TransactWrite estado ENROLLED + outbox
    D-->>R: DynamoDB Streams INSERT outbox
    R->>E: PutEvents EnrollmentConfirmed
    par Actualizar lectura
        E-->>Q: Evento filtrado
        Q-->>P: Entrega
        P->>V: Actualizar cupo absoluto por version
    and Actualizar LMS
        E-->>L: Evento
        L->>LM: PUT sección estudiante idempotente
    and Trazabilidad
        E-->>T: Persistir hito correlacionado
    and Multinube
        E-->>G: Evento
        G->>W: Intercambiar identidad IAM AWS por credencial Google
        W-->>G: Access token temporal vía SA
        G->>U: Publish evento con eventId
        U-->>C: Push autenticado
        C->>F: Transacción dedupe + perfil canónico
        C-->>U: ACK 2xx después de commit
    end
```

También publicar `ReservationCreated` y `ReservationReleased` con cupo absoluto/version del Core para mantener CQRS; no restar dos veces en `EnrollmentConfirmed`. Relay revisa resultados por entrada de PutEvents y reintenta solo fallidas; la publicación puede duplicarse, por ello todos los consumidores deduplican. SQS Callback recibe eventos de pago/registro para reanudar SAGA, no todos los eventos. `EnrollmentConfirmed` se emite únicamente al confirmar registro oficial.

### DS-04 — F07–F08: Consolidación, riesgo y consulta

```mermaid
sequenceDiagram
    autonumber
    participant S as Cloud Scheduler
    participant J as Job Ingesta SaaS / APIs
    participant M as Mocks CRM/LMS/Pagos/Financiero/Atención
    participant P as Pub/Sub Estudiante 360
    participant C as Identidad y Calidad
    participant F as Firestore
    participant R as Motor de Riesgo
    actor T as Tutor
    participant A as API Estudiante 360
    S->>J: Ejecutar job
    J->>M: GET snapshots / cambios desde cursor
    M-->>J: Señales con sourceId, observedAt y version
    J->>P: Publicar SignalObserved
    P-->>C: Push autenticado
    C->>F: Resolver identidad y validar versión
    alt Identidad inequívoca
        C->>F: Commit señal + deduplicación
        C->>R: Recalcular por studentId autenticado
        R->>F: Leer señales y guardar factores/riesgo
        C-->>P: ACK después de persistir
    else Ambigua o desconocida
        C->>F: Guardar cuarentena y motivo
        C-->>P: ACK sin fusionar
    end
    S->>R: Reevaluación periódica autenticada
    T->>A: GET /students/NX-001 con JWT
    A->>F: Consultar perfil y riesgo autorizado
    A-->>T: Perfil, fuentes, frescura y factores
```

Si invocación de riesgo falla después de commit, reentrega de evento debe reintentar cálculo mientras `riskVersion < profileVersion`; Scheduler recupera pendientes. No perder eventos por dedupe prematuro. Job con cursores persistentes por fuente (Firestore), avance solo tras publicación exitosa; reentrega permitida. Para demo, seed mapea los IDs diferentes al mismo estudiante.

### DS-05 — F09: Intervención

```mermaid
sequenceDiagram
    autonumber
    actor T as Tutor
    participant A as API Estudiante 360
    participant F as Firestore
    T->>A: POST /students/NX-001/interventions + JWT
    A->>A: Validar rol TUTOR y ámbito asignado
    alt Autorizado
        A->>F: Transacción intervención + auditoría
        F-->>A: interventionId
        A-->>T: 201 Created
        T->>A: GET /students/NX-001/interventions
        A->>F: Consultar historial autorizado
        A-->>T: Historial actualizado
    else No autorizado
        A-->>T: 403 Forbidden
    end
```

### DS-06 — F10–F11: Recolección, custodia y verificación

```mermaid
sequenceDiagram
    autonumber
    participant S as Cloud Scheduler
    participant J as Job Recolección Evidencias
    participant M as Mocks LMS/Proctoring/M365/Core/Atención
    participant T as Cloud Storage temporal
    participant P as Pub/Sub Evidencias
    participant C as Validación y Custodia
    participant V as Cloud Storage custodia
    participant F as Firestore catálogo
    actor U as Auditor
    participant A as Portal Admin / Consulta Evidencias
    participant W as Integración GCP WIF
    participant E as API Evidencias
    S->>J: Ejecutar job autenticado
    J->>M: Obtener expediente y archivos
    M-->>J: Metadatos y bytes
    J->>T: Guardar objeto temporal
    J->>P: Publicar URI, generación y metadatos
    P-->>C: Push autenticado
    C->>T: Leer bytes de generación exacta
    C->>C: Validar origen y calcular SHA-256
    C->>V: Crear objeto con precondición
    C->>F: Commit catálogo + hash + auditoría
    C-->>P: ACK tras commit
    U->>A: Buscar expediente con JWT
    A->>A: Validar rol y ámbito
    A->>W: Solicitar consulta autorizada
    W->>E: Google ID token con audiencia Cloud Run
    E->>F: Buscar expediente y fuentes
    E-->>W: Resultados
    W-->>A: Resultados
    A-->>U: Expediente
    U->>A: Verificar evidencia
    A->>W: Solicitar verificación
    W->>E: POST /evidence/{id}/verify
    E->>V: Leer bytes y generación custodiada
    E->>F: Leer hash esperado
    E->>E: Comparar SHA-256
    E->>F: Registrar resultado y actor delegado
    E-->>W: VERIFIED o MISMATCH
    W-->>A: Resultado
    A-->>U: Resultado
```

Identidad delegada del auditor: el backend AWS valida JWT/rol; transmite actorId y ámbito solo desde integración de confianza autenticada mediante SA dedicada; Cloud Run verifica IAM y valida claims de contexto de aplicación (no confiar en headers del navegador). Token Google ID para invocar Cloud Run, access token Google para Pub/Sub. Para `generateIdToken`, conceder a identidad federada permiso limitado sobre SA objetivo; no usar claves JSON permanentes. Solo SA de integración tiene run.invoker sobre API Evidencias. Los servicios internos también tienen invocadores limitados.


## 6. Contratos de integración implementables

Base propuesta `/v1`, JSON UTF-8, UTC ISO-8601, importes enteros en céntimos PEN. `Authorization: Bearer <access_token>` para usuarios; SigV4 para integraciones AWS; Google ID token para invocación IAM de Cloud Run. `X-Correlation-Id` generado/validado en entrada; `traceparent` W3C. Nunca usar correlationId como autorización. Respuestas de error uniformes: `{ "code":"CONFLICT", "message":"Solicitud incompatible", "correlationId":"...", "retryable":false }`. 400 formato, 401 token inválido, 403 permiso, 404 recurso no accesible, 409 conflicto/idempotencia, 422 regla de negocio, 429 límite, 503 transitorio. No retornar stack traces.

| Método y ruta | Entrada | Salida / condición | Rol |
|---|---|---|---|
| GET /offer?term=2027-I | periodo | 200 `{sections:[...],asOf:...}` | Student |
| POST /enrollments | sectionIds, term; Idempotency-Key | 202 requestId, status, statusUrl | Student |
| GET /enrollments/{id} | ID | 200 estado, reserva, orderId, importe, hitos resumidos | Student propietario / Admin |
| POST /enrollments/{id}/pay | paymentOrderId; Idempotency-Key | 202 orden existente; nunca nuevo cargo por retry | Student propietario |
| POST /webhooks/payments | evento firmado, timestamp | 202 tras encolado; 401 firma inválida | Azure mock HMAC |
| GET /students/{id} | código | 200 perfil, señales, riesgo, freshness | Tutor asignado |
| POST /students/{id}/interventions | type, note; Idempotency-Key | 201 interventionId | Tutor asignado |
| GET /students/{id}/interventions | código | 200 historial | Tutor asignado |
| GET /evidence?studentId=&courseId=&assessmentId= | filtros | 200 expediente y piezas | Auditor autorizado vía AWS |
| POST /evidence/{id}/verify | evidenceId | 200 VERIFIED/MISMATCH + checkedAt | Auditor autorizado vía AWS |
| GET /evidence/{id}/download | evidenceId | 200 URL firmada breve solo si autorizado y verificado | Auditor autorizado vía AWS |
| GET /operations/{correlationId} | ID | 200 estado, nodos, aristas observadas, timeline, trace refs | Administrator |
| GET /operations/summary | ventana y escenario | 200 métricas agregadas, timestamp | Administrator |
| GET /finops | proyecto demo | 200 estimación, tags, budget, fuente/fecha | Administrator |
| POST /demo/scenarios | scenario, runId | 202 configuración mock aislada por ejecución | Administrator |
| POST /demo/jobs/{job} | runId, job permitido | 202 executionId; lista cerrada ingest/evidence/risk | Administrator |

Ejemplo de solicitud y respuesta:

```json
{"term":"2027-I","sectionIds":["SEC-101"],"runId":"DEMO-01"}
```
```json
{"requestId":"REQ-001","status":"RECEIVED","statusUrl":"/v1/enrollments/REQ-001","correlationId":"COR-001"}
```

El estudiante se obtiene de identidad autenticada y mapping de usuario; no confiar en studentId de payload. `runId` solo para aislamiento demo autorizado; el fallo se configura administrativamente, no desde la ruta de matrícula. La orden de pago se genera en backend. No aceptar importe decidido por cliente.

### 6.1 APIs internas y mocks

| Sistema | Operación | Contrato mínimo y reglas |
|---|---|---|
| Core académico | GET /sections; POST /eligibility; POST /reservations; GET /reservations/{id}; POST /reservations/{id}/release | sección/versión/cupo, estudiante, IDs; reserva atómica; 409 sin cupos; 422 no elegible |
| Core académico | POST /registrations; GET /registrations/{registerId}; GET /changes?cursor= | reservationId, registerId, studentId, sections; registro idempotente, estado definitivo o incierto; cursor opaco |
| Core financiero | GET /accounts/{studentId}; GET /changes?cursor= | deuda en céntimos, vencimiento, versión y observedAt |
| Azure pagos | POST /payment-orders; POST /payment-orders/{id}/capture; GET /payment-orders/{id}; POST /refunds | ID único, importe, moneda, estado y ledger; callback firmado; mismo orderId no cobra otra vez; refundId idempotente |
| LMS | PUT /enrollments/{registerId}; GET /signals; GET /evidence | upsert por registerId; últimos accesos, nota parcial, actividad/intento |
| CRM / Atención / Bolsa / Encuestas | GET /signals?cursor= | sourceId, observedAt, version, datos sintéticos; Atención incluye retiro y reclamo |
| Proctoring / M365 / Core / LMS / Atención | GET /evidence; GET /evidence/{id}/content | metadata, bytes, contentType, expiresAt, sourceVersion, hash opcional |

Mocks deben tener persistencia y estados, no retornar 200 fijo. API Académica encapsula validaciones y reserva; API Pagos encapsula Azure; Procesador Registro/Sync consumen interfaces del Core. La consulta de nota oficial desde Job de Evidencias es integración explícita con mock autorizado; en producción la ruta privada se valida. Simular actualización financiera tras pago/reversa en Azure mock hacia libro financiero mediante operación idempotente; no asumir enlace real Azure–on-prem. No usar credenciales reales de sistemas de la universidad.

### 6.2 Contrato de eventos

Envelope versionado común para EventBridge `detail`, SQS y Pub/Sub. El payload no contiene tokens de SAGA, contraseñas ni DNI real. `eventId` se genera una vez al confirmar transición y se conserva en todas las reentregas.

```json
{
  "schemaVersion":1,
  "eventId":"evt-enrolled-REQ-001-v5",
  "eventType":"EnrollmentConfirmed",
  "source":"gestion-matricula",
  "occurredAt":"2026-12-11T20:00:00Z",
  "correlationId":"COR-001",
  "causationId":"cmd-register-REQ-001",
  "aggregateId":"REQ-001",
  "aggregateVersion":5,
  "traceparent":"00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01",
  "data":{"studentId":"NX-001","registrationId":"REG-001","sections":[{"sectionId":"SEC-101","availableSeats":4,"version":12}]}
}
```

| Evento / comando | Productor → consumidor | Datos adicionales |
|---|---|---|
| ReservationCreated / ReservationReleased | Gestión Reservas → CQRS | reservationId, cupos absolutos y versiones Core |
| PaymentConfirmed / PaymentRejected | Gestión Pagos → Callback | orderId, paymentId, status, importe, moneda |
| RegisterEnrollment (comando) | Gestión Matrícula → SQS Registro | registerId, reservationId, studentId, sections |
| RegistrationResult | Procesador Registro → SQS Resultado | registerId, resultado ENROLLED/REJECTED, motivo, versiones |
| EnrollmentConfirmed | Gestión Matrícula → CQRS, LMS, Trazabilidad, GCP | registro oficial, secciones |
| EnrollmentRejected / PaymentRefunded | servicios de dominio → Trazabilidad | estado, motivo, refundId si aplica |
| SignalObserved | Job Ingesta / Publicador → Pub/Sub Estudiante 360 | source, externalId, signalType, value, observedAt, sourceVersion |
| EvidenceCollected | Job Recolección → Pub/Sub Evidencias | evidenceId, bucket, objectName, generation, source, assessmentId, expectedHash opcional |
| RiskEvaluated / EvidenceVerified | servicios GCP → logs/hitos | resultado, factores/hashMatch, versión; no requiere nuevo tópico |

En Pub/Sub usar JSON codificado base64 según contrato de push, validar envelope y ACK solo después de commit. Eventos de fuentes independientes tienen versiones por fuente/entidad, no comparar versiones de sistemas diferentes. SQS estándar y Pub/Sub se tratan como entrega al menos una vez; ningún supuesto de orden global. DLQ/DLT conservan motivo y correlationId; reprocesar desde herramienta administrativa autorizada. El proveedor de prueba genera webhooks duplicados deliberadamente para AC03.

## 7. Modelo de datos mínimo

### AWS DynamoDB (tablas lógicas; se permiten tablas compartidas con PK/SK documentadas)

| Tabla | Clave / índices | Campos críticos |
|---|---|---|
| OfferView | PK term, SK sectionId | course, schedule, availableSeats, sourceVersion, asOf |
| Requests | PK requestId; GSI studentId/createdAt | status, version, term, sections, correlationId, reservationId, orderId, registerId, amount, executionArn |
| DomainState | PK aggregateId, SK domain | estado reservas/pagos/matrícula, version; outbox items en misma transacción |
| Outbox | PK eventId (o SK OUTBOX#id) | envelope, createdAt; stream INSERT; retención operativa y reconciliación |
| Correlation | PK operationId | requestId, taskToken restringido, tipo, expiración, estado de callback |
| Idempotency | PK actor#operation#key | payloadHash, resultRef, status, expiresAt; escritura condicional |
| ConsumerDedupe | PK consumer#eventId | processedAt, result/version; commit atómico con efecto cuando posible |
| TraceTimeline | PK correlationId, SK timestamp#spanOrEventId | componentId, operation, state, durationMs, traceId, spanId, attempt, source, errorCode |
| MockState | PK runId#entity, SK id | cupos, reservas, deuda, pagos, registros, contadores de fallo, LMS, cursores |
| SyncCheckpoint | PK source | cursor, version, updatedAt; solo si se implementa Sync Académica completo |

`TransactWriteItems` puede abarcar tablas del mismo account/región; mantener estado + outbox atómico. El stream observa registros de outbox; no eliminar hasta entrega recuperable, conservar modo de reenvío ante expiración del stream (24 h) mediante runbook y consulta de pendientes. Usar marca de publicación después de PutEvents exitoso; si se pierde respuesta puede duplicar, consumidores deduplican. TTL no sustituye validación de expiración. Datos sensibles del token separados de lecturas del portal.

### GCP Firestore y Storage

| Colección | Clave | Campos |
|---|---|---|
| students | studentId | perfil, enrollment, profileVersion, sourceRefs, riskScore, riskLevel, riskVersion, factors, freshness |
| identityMap | source#externalId | studentId, confirmed, version |
| students/{id}/signals | source#signalType | value, observedAt, sourceVersion |
| students/{id}/interventions | interventionId | tutorId, type, note, status, timestamps |
| evidence | evidenceId | studentId, courseId, assessmentId, attemptId, source, sourceId, objectName, generation, sha256, collectedAt, retentionUntil, status |
| processedEvents | consumer#eventId | processedAt, stage, result; dedupe y efecto en transacción |
| quarantine | eventId | motivo, referencia no sensible, timestamp |
| sourceCheckpoints | source#job | cursor, updatedAt |
| audit | auditId | actorId, action, targetId, timestamp, result, correlationId |

Buckets separados: `temp` privado con lifecycle, `custody` privado con política de retención configurable, version/generation, objetos pequeños; URL firmada de vida corta solo tras verificar autorización y bytes. Si retención impide destroy inmediato, esperar expiración y documentar; no usar lock permanente. Hash hexadecimal 64 caracteres; no confundir hash de metadatos con hash de bytes.

### Datos de semilla reproducibles

| Entidad | Valores ficticios |
|---|---|
| Estudiante | NX-001, Ana Torres Demo, CRM lead L-001, LMS U-881, cuenta FIN-001 |
| Sección | SEC-101, Arquitectura de Software, 5 cupos, 4 créditos, S/300.00 de matrícula de ejemplo |
| Señales | 9 días sin LMS (+40), deuda vencida S/150 (+30), retiro abierto (+30): ALTO 100 |
| Regla demo | deuda histórica/vencida de otra obligación no bloqueante según fixture; deuda bloqueante de matrícula = 0. Mostrar distinción y probar caso bloqueante separado. |
| Evidencia | ASMT-101, ATT-001; actividad LMS, rúbrica PDF sintética, supervisión TXT/archivo pequeño, nota parcial 15, oficial 16, reclamo abierto |
| Fallo | dos primeras consultas de registro para REQ-001 devuelven 503; tercera acepta; escenario alternativo rechaza definitivamente; escenario incierto registra y pierde respuesta |

Los nombres, importes, umbrales y tiempos son propuestas de demo. Mantener runId y reinicio idempotente de fixtures; no borrar evidencias retenidas ni reutilizar claves de idempotencia entre escenarios nuevos.

## 8. Dashboard de ejecución y observabilidad multinube (obligatorio)

Nombre: **Cloud Operations Dashboard**, vista transversal del Portal Administrativo, no cuarta iniciativa. Layout en pantalla ancha: menú de escenarios a la izquierda, resultado funcional y topología al centro (AWS/GCP/sistemas mock en carriles), timeline y detalle a la derecha, resumen FinOps en pestaña. Usar los mismos nombres, grupos y tipos de conexión del Draw.io V3. Filtrar por iniciativa/operación, resaltar solo nodos realmente observados; no animar un recorrido fijo ni presentar mock como recurso real. Mostrar icono y texto además del color: gris pendiente, azul ejecución observada, verde éxito, rojo error, ámbar reintento/compensación. Estado desconocido cuando faltan datos. Nodos no desplegados se marcan fuera del MVP. El error histórico no desaparece al recuperarse; mostrar intento fallido y éxito posterior.

| Vista | Información y acciones |
|---|---|
| Ejecución | seleccionar runId/correlationId, iniciar escenario autorizado, ver estado de negocio y topología; aristas derivadas de spans/eventos realmente correlacionados |
| Timeline | timestamp, servicio, acción, intento, error y duración observada, traceId/spanId, identificadores de evento, origen real/mock |
| Métricas | latencia p50/p95 con tamaño de muestra, invocaciones, errores, reintentos, mensajes pendientes/DLQ, cobros efectivos, perfiles actualizados, integridad |
| Trazas | enlaces o identificadores verificables de X-Ray y Cloud Trace, historial Step Functions; mostrar hora de última actualización |
| FinOps | tags/labels, presupuesto, estimación por nube y consumo facturado si disponible (con fecha y latencia); no equiparar estimate y factura |

Reutilizar Consulta Trazabilidad y DynamoDB Trazas para hitos de negocio AWS. Para GCP, Consulta Trazabilidad consulta Cloud Logging/Trace mediante WIF con SA de solo lectura limitada al proyecto de demo; alternativamente expone hitos desde API Estudiante 360/Evidencias autenticadas por IAM si el equipo documenta la adaptación. Combinar por correlationId, conservar traceId y span links. El dashboard consume GET /operations/{id} cada ~2 s mientras hay operación activa (configurable), backoff cuando no hay cambios, detiene al finalizar o salir de vista; no consultar directamente Cloud APIs desde navegador. No usar WebSocket obligatorio ni plataforma adicional. Limitar ventana/consulta y cache corta de telemetría para evitar costos. No inferir inicio/final de un span ausente ni simular métricas. El estado de negocio persistido puede aparecer antes que la telemetría exportada; mostrar ambas fuentes separadas.

```json
{"correlationId":"COR-001","status":"PENDING_REGISTRATION","updatedAt":"2026-12-11T20:00:10Z","telemetryAsOf":"2026-12-11T20:00:08Z","nodes":[{"componentId":"aws.processor-registration","state":"RETRYING","attempt":2,"source":"business-event","traceId":"4bf92f3577b34da6a3ce929d0e0e4736"}],"edges":[],"timeline":[{"componentId":"mock.core-academic","operation":"register","status":"ERROR","errorCode":"CORE_UNAVAILABLE","attempt":1,"origin":"mock","observedAt":"2026-12-11T20:00:06Z"}]}
```

### DS-07 — Dashboard y telemetría

```mermaid
sequenceDiagram
    actor Admin
    participant UI as Portal / Cloud Operations
    participant API as Consulta Trazabilidad
    participant D as DynamoDB Trazas
    participant X as CloudWatch / X-Ray
    participant W as WIF SA lectura
    participant G as Cloud Logging / Cloud Trace
    Admin->>UI: Seleccionar operación COR-001
    loop Polling acotado mientras activa
        UI->>API: GET /operations/COR-001 con JWT
        API->>D: Consultar hitos y estado persistido
        API->>X: Consultar trazas y métricas disponibles
        API->>W: Obtener credencial temporal de lectura
        W->>G: Consultar por traceId o correlationId
        G-->>API: Telemetría disponible y timestamp
        API-->>UI: Nodos, conexiones observadas, timeline y frescura
        UI->>UI: Resaltar estados reales; desconocido si no hay datos
    end
```

## 9. Seguridad e identidad

Modo principal `AUTH_MODE=entra`: tenant universitario, verificar permisos App Registration y asignación de roles (acceso a suscripción no implica permisos de directorio). SPA MSAL Authorization Code + PKCE, redirect URIs exactas; App Registration SPA y API(s) con audience/scopes acordados. Usar access token, no ID token para APIs. Configurar issuer tenant específico, JWKS con rotación/cache, algoritmo permitido, audience, exp/nbf y roles/scopes; rechazar tokens inválidos y usuarios sin rol. API Gateway Lambda Authorizer; Cloud Run Estudiante 360 admite invocación HTTPS de usuario con JWT validado en aplicación para las rutas funcionales, no equivale a autenticación IAM de Google. I-03 IAM privado de invocación (no `allUsers`), invocado por AWS vía WIF; rutas internas GCP usan SA Google y audience nativa. Separar rutas internas/usuario; no autorizar un token humano como SA ni aceptar actorId del navegador. El API público de demo sustituye private API solo como reducción explícita; no simula red corporativa.

Roles `Student`, `Tutor`, `Auditor`, `Administrator` (nombres exactos en token); mapear `sub`/oid+issuer a cuenta ficticia. Student solo sus solicitudes; Tutor solo estudiantes asignados; Auditor solo expedientes autorizados; Administrator opera demo y telemetría, sin privilegio implícito para leer evidencias. Aplicar autorización por recurso además de rol. CORS orígenes exactos, HTTPS, rate limiting, secretos fuera de repositorio. Sin datos reales.

Contingencia `AUTH_MODE=mock`: proveedor de identidad de prueba con cuentas ficticias predefinidas y JWT firmados asimétricamente (RS256, clave privada solo servidor, JWKS público, issuer/audience propios, exp corta ~10 min). Puede implementarse en Lambda/API Gateway de mocks, con login de cuentas de prueba autenticadas, sin emitir tokens arbitrarios por rol solicitado. Modo elegido por despliegue/configuración, no botón público; los backends aceptan un único issuer configurado, nunca ambos por defecto. Frontend usa adaptador de autenticación; MSAL solo en modo Entra. No almacenar secretos en SPA; mantener roles, autorización y validación idénticos. Indicar claramente en UI y evidencia que es mock y no Entra real; no usar en producción. Terraform configura infraestructura del mock; registro Entra mediante provider azuread si permisos, o documentar dependencia preexistente del tenant y no afirmar que se aprovisionó por IaC si no ocurrió. Ninguna credencial real en tfvars ni outputs.

WIF real independiente del modo de usuario: pool/provider restringido a cuenta y rol AWS de publicación/integración; binding de principal externo a SA dedicada; credenciales temporales por STS, impersonación cuando corresponda. SA publicador `pubsub.publisher` solo tópico destino; SA integración `run.invoker` solo API Evidencias; SA observabilidad permisos mínimos para lectura en proyecto demo. Para generar ID token usar IAM Credentials y permiso específico `iam.serviceAccounts.getOpenIdToken` sobre SA objetivo. Validar mapping/attribute condition del rol asumido; no autorizar toda cuenta por defecto. Sin claves JSON de SA. Push Pub/Sub con SA dedicada, `run.invoker` y permisos de token del service agent según configuración; DLT permisos de forwarding y suscripción. Jobs y Scheduler con SA de ejecución separada y permiso de invocación acotado.

### DS-08 — Identidad de usuario y servicio

```mermaid
sequenceDiagram
    actor U as Usuario
    participant P as SPA
    participant I as Entra ID o IdP Mock
    participant A as API Gateway / Authorizer
    participant C as API Estudiante 360
    participant W as Integración AWS / WIF
    participant E as API Evidencias IAM
    U->>P: Iniciar sesión
    P->>I: PKCE (Entra) o login demo autenticado (mock)
    I-->>P: Access token firmado
    P->>A: Solicitud con Bearer
    A->>A: Validar issuer, audiencia, firma, rol y ámbito
    alt Tutor consulta perfil
        P->>C: Access token para API GCP
        C->>C: Validar JWT y asignación
        C-->>P: Perfil permitido
    else Auditor autorizado
        A->>W: Solicitud con contexto delegado validado
        W->>W: STS e impersonación SA; Google ID token
        W->>E: Invocación IAM y contexto de auditor
        E-->>W: Evidencia autorizada
        W-->>A: Resultado
        A-->>P: Resultado
    else Token o permiso inválido
        A-->>P: 401 / 403 según causa
    end
```

## 10. Telemetría obligatoria

AWS Lambda: OpenTelemetry SDK/ADOT compatible con runtime, exportar spans a X-Ray y logs estructurados a CloudWatch, métricas nativas y métricas de negocio de bajo cardinalidad. GCP Cloud Run Services/Jobs: SDK OpenTelemetry, exportador/Collector compatible (sidecar solo si se implementa y documenta; no obligatorio), Cloud Trace, Cloud Logging y Cloud Monitoring. Usar W3C Trace Context para HTTP y transportar `traceparent`/`tracestate` permitido y correlationId en metadata de SQS/EventBridge/Pub/Sub. Extraer contexto antes de procesar; para procesamiento asíncrono crear span consumidor con parent o link según semántica y registrar relación. Correlacionar incluso si X-Ray/Cloud Trace muestran trazas separadas. Configurar instrumentación de SDK AWS/HTTP/Google y spans manuales para decisiones de negocio y mocks. No exportar payloads sensibles ni taskToken. Logs JSON: timestamp, severity, service.name, environment, initiative, correlationId, traceId, spanId, eventId, operation, attempt, outcome, durationMs, errorCode. No usar requestId/traceId como dimensión de métrica de alta cardinalidad. Sampling alto en demo de bajo volumen, configurable en producción; flush de spans al cerrar jobs/Lambda. Mostrar evidencia de spans exportados de ambos proveedores, no únicamente logs locales.

Métricas mínimas: `enrollment_requests`, `enrollment_completed`, `payment_captures`, `duplicate_suppressed`, `registration_retries`, `registration_errors`, `student_profiles_updated`, `risk_evaluated`, `evidence_verified`, `evidence_mismatch`; contadores por ambiente/iniciativa/outcome; duración histogram; cola visible y DLQ por métricas proveedor. Alarma simple para DLQ>0 y error persistente; GCP alertas por DLT/backlog si permisos. Latencia de visualización objetivo demo: hitos en ≤5 s después de persistir bajo carga baja (medir); trazas nativas pueden tardar más, registrar retraso real y mostrar asOf. No inventar percentiles para muestras insuficientes.

## 11. Matriz completa de patrones y evidencias

| ID | Patrón / estilo | Implementación concreta | Evidencia / condición |
|---|---|---|---|
| PAT01 | CQRS | comandos SAGA separados de OfferView, proyección por eventos | AC01, AC08; demo |
| PAT02 | Saga Orchestration | Step Functions Standard + callbacks + compensación | AC02,04,05,06; demo recuperación |
| PAT03 | EDA | Outbox→EventBridge→SQS→Pub/Sub→Cloud Run | AC08,09; demo |
| PAT04 | Transactional Outbox | estado y evento escritos atómicamente; relay recuperable | AC18; prueba técnica |
| PAT05 | Publish/Subscribe | fan-out EventBridge y suscripciones Pub/Sub | AC08,09; demo |
| PAT06 | Queue-Based Load Leveling | SQS registro, límite de concurrencia consumidor | AC19; prueba técnica |
| PAT07 | Retry | backoff acotado, no reintentar rechazos definitivos | AC04; demo |
| PAT08 | Idempotent Consumer | dedupe persistente/condicional, versionado | AC03,09,14; demo/prueba |
| PAT09 | Compensating Transaction | reversa confirmada + liberación | AC06; prueba técnica |
| PAT10 | API Gateway | acceso REST AWS, autorización y rutas centralizadas | AC20 |
| PAT11 | Adapter | contratos aislados Core/Pagos/LMS/SaaS, errores normalizados | AC02,13; revisión código |
| PAT12 | Asynchronous Request-Reply | 202 + requestId + consulta de estado | AC02,04; demo |
| PAT13 | Materialized View | OfferView y perfil operacional Firestore | AC01,10; demo |
| PAT14 | Claim Check | objeto temporal + referencia/generación por Pub/Sub | AC13,14; demo |
| PAT15 | Federated Identity | WIF real AWS→GCP; Entra si disponible | AC09,20; demo evidencia WIF |
| PAT16 | Dead Letter Queue | redrive SQS y DLT Pub/Sub con procedimiento | AC05,19; prueba técnica |

Microservicios: separación de responsabilidades y despliegues independientes de Lambdas/Cloud Run, pero no acreditar un patrón de microservicios completo sin demostrar autonomía y contratos; DDD: dominios académico, pagos, perfil, evidencias identificados, no atribuir implementación DDD solo por nombres. Scheduler-Agent-Supervisor, Circuit Breaker, Bulkhead, Event Sourcing y Strangler Fig no se declaran implementados. Sidecar solo si se utiliza realmente. Los patrones relacionados no se cuentan artificialmente como evidencia independiente; para el mínimo académico demostrar inequívocamente CQRS, SAGA y EDA, además de los demás que se materialicen. Referencias de patrones para consulta: https://learn.microsoft.com/azure/architecture/patterns/ y https://docs.aws.amazon.com/prescriptive-guidance/latest/cloud-design-patterns/ .

## 12. Infraestructura como código y repositorio

Terraform es obligatorio para todos los recursos del MVP: no crear recursos manualmente en consolas y luego omitirlos del código. Prerrequisitos externos (cuentas, proyectos habilitados para facturación, tenant, permisos y backend de estado) se documentan explícitamente; bootstrap IaC separado donde sea posible. Proveedores aws/google/azuread (este último solo si autorizado), versiones fijadas y lockfile. Regiones propuestas AWS us-east-1 / GCP us-central1, validar cuotas/disponibilidad. No NAT, VPN, clusters ni mínimos de instancias permanentes para demo salvo justificación. Cloud Run min instances 0 y max limitado; jobs con timeout y límite de tareas. SQS event source mappings con límites de concurrencia compatibles y Lambda reserved concurrency; API throttling. IAM least privilege, encryption at rest, buckets privados, TTL/lifecycle, logs 7–14 días de ejemplo; sin secretos en state público. Remote state protegido/encriptado con bloqueo y acceso restringido; backend separado para no destruirlo accidentalmente.

```text
nexo-global-mvp/
  SPECIFICATION.md
  architecture/                   # Draw.io V3 y registro de diferencias MVP
  frontend/                       # SPA, MSAL/adaptador demo, dashboard
  aws/                            # handlers, ASL, tests
  gcp/                            # servicios, jobs, imágenes y tests
  mocks/                          # APIs, fixtures, escenarios, IdP opcional
  contracts/                      # OpenAPI, JSON Schema, ejemplos de eventos
  infra/bootstrap/
  infra/modules/{aws,gcp,identity,finops}/
  infra/environments/demo/        # tfvars.example sin secretos
  scripts/                        # build, deploy, seed, smoke, reset, destroy
  tests/{contract,integration,e2e}/
  evidence/                       # resultados, trazas, costos, manifiesto
  README.md
```

Despliegue: (1) verificar cuentas, cuotas, tenant y permisos billing/WIF; (2) bootstrap backend y registries mediante Terraform; (3) build reproducible de ZIP e imágenes con digest inmutable, publicar artefactos; (4) `terraform fmt -check`, `init`, `validate`, `plan -out=demo.tfplan`, revisión y `apply demo.tfplan`; (5) seed por script autenticado, smoke test; (6) segundo plan sin cambios inesperados; (7) exportar evidencia y `terraform destroy` al terminar, respetando retención y backend. Build/push/seed no son creación manual de infraestructura; automatizar en script documentado. Salidas no sensibles: URLs, regiones, nombres de recursos, budget IDs, modo auth. No publicar state/plan con secretos. Configurar Cloud Scheduler, EventBridge rules, DLQ/DLT, roles y permisos de log/trace en Terraform, no mediante pasos manuales ocultos. Para demo usar API Gateway regional compartido con rutas separadas, sin fingir private endpoint; documentar diferencia y riesgo mitigado por auth/throttling.

## 13. FinOps y estimación mensual

Tags/labels obligatorios en recursos que los soporten: `project=nexo-global`, `environment=demo`, `initiative=i01|i02|i03|shared`, `cost_center=utech`, `managed_by=terraform`, `owner=architecture-team`. AWS provider default_tags + tags explícitos donde no se heredan; GCP labels en recursos compatibles, no confundir con Resource Manager tags. Inventario de excepciones (recursos no etiquetables) y asociación por proyecto/stack/nombre. Activar cost allocation tags de AWS desde permisos de billing o documentar bloqueo; facturación GCP filtrar labels/proyecto donde sean visibles. Propagación y costos reales pueden tardar; dashboard muestra fecha y estado. Presupuestos propuestos USD 20 AWS y USD 20 GCP, alertas 50/80/100% por correo del equipo; permisos billing necesarios. Budget no es hard cap, usar cuotas/concurrencia/max instances/destroy. Si no hay permisos, gestionar antes de aceptar AC23; documentar excepción explícita, no fingir que está configurado.

Estimación preliminar sin free tier, créditos ni impuestos, para 1 mes de demo, no capacidad de producción. Supuestos: 1,000 matrículas, 100,000 llamadas API, 300,000 invocaciones Lambda 512 MB × 0.3 s, 30,000 transiciones Standard, 300,000 operaciones de SQS, 30,000 eventos EventBridge, 200,000 escrituras/500,000 lecturas DynamoDB (unidades equivalentes, incluir transacciones), 1 GB datos, 2 GB logs AWS; GCP 100,000 solicitudes Cloud Run, 30,000 vCPU-s y 15,000 GiB-s (jobs incluidos), 100,000 escrituras/300,000 lecturas Firestore, 1 GB datos, 2 GB mensajes Pub/Sub facturables, 2 GB objetos, 2 GB logs, 3 GB egress total aproximado. Supuestos a reemplazar con métricas del despliegue. Valores unitarios ilustrativos USD, redondeados; algunos son provisiones conservadoras, no cotización confirmada.

| AWS rubro | Cálculo preliminar | USD/mes |
|---|---|---:|
| Lambda | 45,000 GB-s × .000016667 + .3 M × .20 | 0.81 |
| Step Functions Standard | 30,000 × .000025 | 0.75 |
| API Gateway REST | .1 M × 3.50 | 0.35 |
| SQS / EventBridge | .3 M × .40 + .03 M × 1 | 0.15 |
| DynamoDB | provisión para operaciones/transacciones/streams y 1 GB | 1.50 |
| S3 / CloudFront / egreso | provisión tráfico y objetos pequeños | 1.00 |
| CloudWatch / X-Ray | 2 GB × .50 + provisión consultas, alarmas, métricas y trazas | 5.00 |
| Secrets / otros | provisión secretos, artefactos y extras | 3.00 |
| **Subtotal AWS** | | **12.56** |

| GCP rubro | Cálculo preliminar | USD/mes |
|---|---|---:|
| Cloud Run Services/Jobs | 30k vCPU-s × .000024 + 15k GiB-s × .0000025 + .1 M × .40 | 0.80 |
| Pub/Sub | 2 GiB aprox. × 40/1024 | 0.08 |
| Firestore | provisión regional para operaciones, índices y 1 GB | 1.00 |
| Cloud Storage | provisión 2 GB, operaciones y egreso | 1.00 |
| Cloud Scheduler | 3 jobs × .10 | 0.30 |
| Logging / Monitoring / Trace | provisión 2 GB logs, métricas y trazas | 4.00 |
| Artifact Registry / Secret Manager / egreso | provisión | 3.00 |
| **Subtotal GCP** | | **10.18** |

**Total estimado USD 22.74/mes; con 30% contingencia ≈ USD 29.56/mes.** Azure: no hay workload de pagos real; costo incremental de Entra se supone 0 si tenant/licencia existente admite uso básico sin premium; verificar condiciones de la universidad, no afirmar costo cero de toda suscripción. Mock IdP incluido en estimación AWS. Excluir VPN/NAT reales, WAF si no desplegado, dominios, licencias SaaS, cargas de producción y BigQuery histórico. Si se agrega alguno, recalcular antes de deploy. Los valores de Cloud Run mezclan servicios y jobs como aproximación; validar tiempo mínimo facturable de jobs y tarifas por modalidad. No aplicar descuentos gratuitos sin confirmar elegibilidad.

Fuentes oficiales de consulta: https://calculator.aws/ ; https://aws.amazon.com/lambda/pricing/ ; https://aws.amazon.com/step-functions/pricing/ ; https://aws.amazon.com/cloudwatch/pricing/ ; https://aws.amazon.com/eventbridge/pricing/ ; https://aws.amazon.com/api-gateway/pricing/ ; https://aws.amazon.com/sqs/pricing/ ; https://aws.amazon.com/dynamodb/pricing/ ; https://cloud.google.com/products/calculator ; https://cloud.google.com/run/pricing ; https://cloud.google.com/pubsub/pricing ; https://cloud.google.com/firestore/pricing ; https://cloud.google.com/storage/pricing ; https://cloud.google.com/products/observability/pricing . Consulta preliminar 2026-12-11; no se ejecutaron calculadoras con inventario real. Entregar exportación/capturas de calculadoras con SKU, región, cantidades, fecha, moneda y total por nube antes de defensa; comparar consumo real disponible. No prometer ahorro empresarial del 18%.

## 14. Criterios de aceptación y pruebas reproducibles

Ejecutar con datos aislados por runId y registrar `PASS/FAIL`, fecha, commit, ambiente, correlationId, evidencia y responsable. No usar capturas prefabricadas como prueba. Los umbrales de tiempo siguientes son objetivos de laboratorio de bajo volumen, no SLA del caso.

| ID | Prueba (Dado / Cuando) | Resultado verificable | Trazabilidad |
|---|---|---|---|
| AC01 | Core mock indisponible; consultar oferta 10 veces | HTTP 200, vista con asOf; contador de llamadas Core no aumenta | F01, CQRS |
| AC02 | Alumno elegible y cupo disponible; iniciar y pagar | 202, reserva atómica, orden única, registro oficial, ENROLLED; 1 cargo | F02, SAGA |
| AC03 | Repetir pago y webhook, misma clave; luego payload distinto | 1 captura efectiva, 1 registro; duplicado sin efectos; 409 para clave reutilizada con payload distinto | F02/F04, idempotencia |
| AC04 | Core falla dos veces después del pago, luego responde | PAID/PENDING_REGISTRATION visible, al menos 2 intentos fallidos registrados, recuperación automática ENROLLED, 1 cargo | F03/F04, Retry |
| AC05 | Core registra pero pierde respuesta; luego fallo incierto persistente en otra ejecución | consulta por registerId evita segundo registro; caso incierto termina MANUAL_REVIEW y DLQ cuando corresponde, sin reversa ciega | F04 |
| AC06 | Core rechaza definitivamente y confirma no registrado | SAGA compensa; reversa confirmada única, reserva liberada, REFUNDED | F04 |
| AC07 | Administrador consulta operación y estudiante consulta su solicitud | timeline y estados consistentes; otro alumno no accede | F05 |
| AC08 | Confirmar matrícula | EventBridge entrega a CQRS y LMS; cupo absoluto actualizado por versión; sección en LMS mock; duplicado sin doble decremento | F05, Pub/Sub |
| AC09 | Publicar evento AWS a GCP mediante WIF | entrega Pub/Sub y escritura Firestore reales; mismo eventId/correlationId; reentrega sin duplicidad; no claves SA permanentes | F06 |
| AC10 | Ingestar señales con IDs distintos y un evento obsoleto/ambiguo | perfil NX-001 reúne fuentes correctas; evento viejo no sobreescribe; ambiguo en cuarentena | F06/F07 |
| AC11 | Ingestar 9 días sin LMS, deuda vencida y retiro abierto | nivel ALTO 100 y factores explicados; datos faltantes generan INCOMPLETE | F08 |
| AC12 | Tutor autorizado registra intervención; otro no asignado intenta | intervención persistida y auditada; 403 al no autorizado | F09 |
| AC13 | Ejecutar Job de evidencias | objeto temporal real, referencia Pub/Sub, custodia y catálogo con fuentes, hash/generación; expediente completo o faltantes explícitos | F10, Claim Check |
| AC14 | Reentregar EvidenceCollected; simular fallo después de guardar objeto | no duplicar documento/catálogo; recuperación idempotente; ACK después de persistir | F10 |
| AC15 | Auditor verifica bytes custodiados | VERIFIED y registro de auditoría; hash esperado vs calculado | F11 |
| AC16 | Verificar copia de prueba alterada | MISMATCH auditado, descarga bloqueada; original preservado | F11 |
| AC17 | Usuario sin permiso consulta evidencia; revisar política de retención | 403/404 sin exposición; bucket privado, retención visible; links de descarga con expiración | F11 |
| AC18 | Fallo inyectado de relay tras commit de estado/outbox | estado y evento durable; reenvío recupera publicación; consumidores toleran duplicación | Outbox |
| AC19 | Encolar lote mayor que límite de consumidor; mensaje venenoso | concurrencia limitada y backlog observable; redrive a DLQ/DLT y procedimiento de recuperación documentado | Load Leveling, DLQ |
| AC20 | JWT inválido, expirado, audiencia incorrecta y rol no permitido; token válido | 401/403 correctos, backend valida; modo Entra o mock explícito; WIF no depende del login | Seguridad |
| AC21 | Ejecutar I-01→I-02 y verificar evidencia | spans reales AWS y GCP, correlationId enlazable, logs y métricas de ambos; error y retry visibles | Observabilidad |
| AC22 | Seleccionar operación real en dashboard | nodos/estado/aristas sustentados por eventos/spans; actualización de hitos objetivo ≤5 s; sin animación ficticia; muestra timestamps y enlaces a trazas | Dashboard |
| AC23 | Desplegar con Terraform | inventario recursos, tags/labels compatibles, excepciones, presupuesto AWS/GCP y estimaciones por nube; estado real de permisos/alertas | FinOps |
| AC24 | Desde ambiente limpio ejecutar pipeline | plan/apply reproducible, AWS y GCP reales, smoke tests, segundo plan sin drift no explicado; destroy probado o impedimento de retención documentado | Hito 4 |
| AC25 | Dos solicitudes compiten por último cupo y otra presenta deuda bloqueante | solo una reserva, cupo nunca negativo, deuda impide reserva/pago; no depender de vista CQRS | F02 |
| AC26 | Repetir demo completa con fixtures nuevos | duración ≤300 s, resultados reales, sin datos personales ni secretos | Demo |

### Matriz de cumplimiento del hito 4 (no equivale a certificación de cumplimiento)

| Mandato textual del enunciado, p. 2 (paráfrasis) | Entregable requerido | Aceptación |
|---|---|---|
| MVP basado en solución TO BE recomendada | SPA y servicios reales, V3 y registro diferencias | AC01–17, AC25 |
| Mínimo dos nubes | AWS + GCP, inventario y trazas | AC09,21,24 |
| Mínimo tres patrones | CQRS + SAGA + EDA como mínimo inequívoco; restantes según matriz | AC01,02,04,08,09,18,19 |
| Despliegue completamente IaC | repositorio Terraform, ejecución plan/apply | AC24 |
| Costos mensuales por nube | estimación y cálculo actualizado por región/consumo | AC23 |
| API mock permitida para integraciones | contratos y servicios mock persistentes, no sustituir cloud/patrones | AC02–06,10,13 |

Entra ID, WIF, etiquetas, dashboard y telemetría son requisitos acordados por el equipo, no mínimos textuales adicionales del enunciado. Entra tiene contingencia mock; WIF, AWS/GCP, patrones y telemetría permanecen reales. El resultado es una especificación, todavía no evidencia de implementación ni aprobación académica.

## 15. Guion de demostración de cinco minutos

Usar SPA con modo presentación: resultado funcional y topología en paralelo; abrir previamente las consolas de trazas y Terraform/costos para evitar esperas. Autenticarse antes de iniciar cronómetro y mostrar el modo de identidad y rol sin revelar credenciales. Preparar NX-001 y expediente sintético; simular fallos mediante backend mock real. Para operaciones de ingesta más largas, iniciar Job antes de la demo y mostrar ejecución registrada con su correlationId; no atribuir un resultado previo a una ejecución recién iniciada.

| Tiempo | Acción en vivo | Resultado y evidencia |
|---|---|---|
| 00:00–00:10 | Presentar objetivos y arquitectura | Tres riesgos y dos nubes reales |
| 00:10–02:00 | Consultar oferta CQRS, seleccionar sección, iniciar reserva y pago, provocar timeout y repetir pago, observar recuperación | Dashboard muestra API/Lambda/SAGA/cola/Core mock, error, retry, ENROLLED, un cargo y registro único; evento a LMS y GCP |
| 02:00–03:10 | Cambiar a Estudiante 360, mostrar NX-001 y actualización, factores ALTO, registrar intervención | Evento AWS–GCP, matching de identidad, fuentes/frescura, Firestore y acción tutor |
| 03:10–04:00 | Consultar expediente, mostrar recolección/custodia, ejecutar verificación | fuentes LMS/proctoring/M365/Core/Atención, hash, VERIFIED, auditoría; mostrar copia negativa si tiempo |
| 04:00–04:35 | Dashboard técnico: seleccionar correlationId del fallo; abrir trazas AWS/GCP y métricas | logs reales, intentos y spans; contexto multinube enlazable; explicar desfase si hay |
| 04:35–05:00 | Mostrar Terraform, inventario de etiquetas, estimación AWS/GCP y patrones | cumplimiento hito 4, costos por nube, IaC y resultados de pruebas |

Ensayar al menos dos veces con cronómetro. Los casos de reversa, mensajes venenosos, acceso denegado, concurrencia y fallo incierto se muestran en evidencia preejecutada reproducible, no son necesariamente pasos de los cinco minutos. Si falla la red, utilizar grabación/captura real de ensayo, declarar contingencia y no presentar como ejecución en vivo. Ningún valor ficticio se muestra como medición.

## 16. Plan de implementación para el desarrollador

| Orden | Incremento | Salida verificable |
|---|---|---|
| 1 | Bootstrap Terraform, repositorio, autenticación, contratos y fixtures | infraestructura mínima AWS/GCP, roles, login y smoke test; decidir modo Entra/mock según permisos |
| 2 | I-01: APIs, CQRS, Core/pagos mock, reserva y SAGA | AC01–07,25 |
| 3 | Outbox, SQS, EventBridge, LMS, WIF, Pub/Sub | AC08,09,18,19 |
| 4 | I-02: Jobs, identidad, señales, riesgo, intervención | AC10–12 |
| 5 | I-03: recolección, catálogo, custodia y verificación | AC13–17 |
| 6 | Instrumentación transversal desde incremento 1; integrar dashboard, FinOps y pruebas | AC20–24 |
| 7 | Ensayo, evidencia, documentación y limpieza | AC26 y paquete de defensa |

No postergar instrumentación hasta el final. Probar verticalmente cada incremento antes del siguiente; evitar desarrollar todos los servicios sin un flujo extremo a extremo funcionando. Lenguaje/runtime y framework de SPA quedan a elección del desarrollador según experiencia y compatibilidad con OTel, sin cambiar contratos ni patrones. Propuesta simple: un monorepo, runtime soportado común cuando sea práctico, SPA TypeScript, imágenes GCP reproducibles; no imponer framework innecesario. Cambios respecto a V3 o contratos se anotan en registro de diferencias/ADR de MVP con motivo, impacto y aprobación del equipo.

## 17. Definition of Done y entrega al equipo

- [ ] F01–F11 implementadas y dashboard transversal conectado a backend real.
- [ ] AC01–AC26 ejecutadas con evidencia, o excepción aceptada explícitamente por el equipo y declarada en defensa; no marcar requisito obligatorio como cumplido si falta evidencia.
- [ ] AWS y GCP reales; WIF real; autenticación Entra real o contingencia mock identificada.
- [ ] Patrones acreditados por código, configuración y pruebas; mínimo académico de tres sin duplicar conteo.
- [ ] Terraform reproducible, tags/labels, estimaciones mensuales por nube y presupuesto/alertas configurados o bloqueo explicitado.
- [ ] Logs, métricas y trazas en ambos proveedores y dashboard con timestamps y correlationId.
- [ ] Contratos OpenAPI/JSON Schema actualizados respecto de esta especificación; sin secretos ni datos reales en repo/evidencias.
- [ ] Demo ensayada en ≤5 minutos; evidencia de escenarios negativos y recuperación.
- [ ] README con prerrequisitos, build/deploy/seed/smoke/reset/destroy, URL y roles sin credenciales; inventario de recursos y costos.
- [ ] Diferencias MVP/TO BE documentadas; no declarar disponibilidad 99.9%, reducción real de deserción, ahorro 18% ni escalabilidad a 9,000 usuarios con esta demo.

### Decisiones, supuestos y dependencias abiertas

| ID | Estado | Detalle |
|---|---|---|
| SUP-01/02 | Acordados como supuestos | Core Financiero independiente on-prem y conciliación financiera en Azure; mocks representan capacidades, no infraestructura confirmada |
| MVP-ADR-01 | Propuesta técnica para implementación | SPA única, API regional compartida para demo; no VPN/private endpoint productivo; autorización real |
| MVP-ADR-02 | Acordado con contingencia | Entra ID si tenant y permisos; IdP mock firmado si no; WIF AWS→GCP siempre real |
| MVP-ADR-03 | Propuesta técnica | polling 2 s configurable, dashboard reutiliza trazabilidad; telemetría nativa puede retrasarse |
| MVP-ADR-04 | Propuesta técnica | históricos sintéticos sin BigQuery real, Sync Académica simplificada, DNS/ACM y SNS fuera del mínimo; no retirar del TO BE |
| MVP-ADR-05 | Propuesta técnica | notas oficiales vía Core mock para expediente I-03; relación a explicitar frente a V3, sin servicio cloud adicional |
| DEP-01 | Pendiente | acceso AWS/GCP, facturación, permisos IAM/WIF y budget; acceso Azure informado, permisos Entra aún no verificados |
| DEP-02 | Pendiente | región/cuotas y costo definitivo mediante calculadoras; políticas de retención y seguridad productivas no inferidas |
| DEP-03 | Pendiente | confirmar con desarrollador reglas de demo, contratos, tiempos y reducción de arquitectura, sin ampliar alcance |

### Documentos de referencia del paquete

1. *Enunciado del Proyecto Integrador Final – Edición 2*, p. 2 (hito Implementación).
2. *Caso 4a – Universidad Nexo Global*, objetivos estratégicos, contexto y cadena de valor.
3. *Caso 4b – Universidad Nexo Global – Anexo*, riesgos priorizados 1–3.
4. `Universidad_Nexo_Global_Arquitectura_Fisica_TO_BE_v3.drawio`, arquitectura empresarial de referencia, no modificada por este documento. Los endpoints HTTPS de capa 2 son interfaces de los servicios Cloud Run de capa 3, no despliegues adicionales.

**Fin de la especificación.** La entrega al desarrollador es este Markdown junto con el Draw.io y los tres PDFs de referencia. No contiene código del MVP desplegado; contiene instrucciones para construirlo, verificarlo y defenderlo.
