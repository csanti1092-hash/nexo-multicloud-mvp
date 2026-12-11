// Generado por scripts/publish-frontend.sh a partir de los outputs de Terraform.
// No contiene secretos: sólo configuración pública.
window.NEXO_CONFIG = {
  apiBase: "",              // mismo origen (CloudFront enruta /v1/* e /idp/* a API Gateway)
  authMode: "mock",         // "mock" | "entra" (ver docs/05-seguridad.md)
  environment: "demo",
  version: "5.0.0",
  term: "2027-I",
  pollMs: 2000,
  clouds: { aws: "us-east-1", gcp: "us-central1", azure: "eastus2" },
  paymentsProvider: "azure"
};
