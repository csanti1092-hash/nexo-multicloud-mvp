// Catálogo de componentes con los MISMOS nombres del Draw.io V3 (SPEC §8).
// componentId = identificador emitido por el backend en hitos/logs.
// out: true -> parte del TO BE pero fuera del MVP (no se anima ni se simula).

export const LANES = [
  { id: "aws", title: "AWS · I-01 Matrícula resiliente", nodes: [
    ["aws.offer", "Oferta Académica"], ["aws.saga-start", "Inicio / Consulta SAGA"],
    ["aws.reservations", "Gestión Reservas"], ["aws.payments", "Gestión Pagos"],
    ["aws.webhook", "Webhook Pagos"], ["aws.registration", "Gestión Matrícula"],
    ["aws.registration-processor", "Procesador Registro"], ["aws.relay-outbox", "Relay Outbox"],
    ["aws.eventbridge", "EventBridge"], ["aws.callback", "Callback SAGA"],
    ["aws.cqrs-projector", "Proyector CQRS"], ["aws.trace", "Trazabilidad"],
    ["aws.lms-integration", "Integración LMS"], ["aws.gcp-publisher", "Publicador GCP (WIF)"],
    ["aws.gcp-integration", "Integración GCP (WIF)"],
    ["aws.vpn", "Site-to-Site VPN", true], ["aws.sync", "Sync Académica", true], ["aws.sns", "Amazon SNS", true],
  ] },
  { id: "azure", title: "Azure · SUP-02", nodes: [
    ["azure.payments", "Pagos Digitales"], ["azure.support", "Atención y Reclamos"],
    ["azure.appinsights", "Application Insights"], ["azure.entra", "Microsoft Entra ID", true],
  ] },
  { id: "gcp", title: "GCP · I-02 Estudiante 360 / I-03 Evidencias", nodes: [
    ["gcp.pubsub-e360", "Pub/Sub Estudiante 360"], ["gcp.identity-quality", "Identidad y Calidad"],
    ["gcp.firestore", "Firestore"], ["gcp.risk-engine", "Motor de Riesgo"], ["gcp.api-e360", "API Estudiante 360"],
    ["gcp.job-ingest", "Ingesta SaaS / APIs"], ["gcp.job-evidence", "Recolección Evidencias"],
    ["gcp.custody", "Validación y Custodia"], ["gcp.storage-custody", "Cloud Storage custodia"],
    ["gcp.api-evidence", "API Evidencias"], ["gcp.bigquery", "BigQuery histórico", true],
  ] },
  { id: "mock", title: "Sistemas corporativos (mock)", nodes: [
    ["mock.core-academic", "Core Académico"], ["mock.core-financial", "Core Financiero"],
    ["mock.lms", "LMS"], ["mock.payments", "Pagos (contingencia AWS)"],
    ["mock.saas", "Salesforce / Bolsa / Encuestas"], ["mock.proctoring", "Proctoring / M365"],
  ] },
];

export const NAME = Object.fromEntries(LANES.flatMap((l) => l.nodes.map(([id, n]) => [id, n])));
