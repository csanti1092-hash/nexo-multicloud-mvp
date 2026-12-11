# =============================================================================
# Stack AWS · I-01 Matrícula resiliente + mocks + IdP de demo + portal (SPA)
# Patrones: CQRS, SAGA (Step Functions), EDA (Outbox/Streams/EventBridge/SQS),
# Load Leveling, Retry, Idempotent Consumer, DLQ, API Gateway, Federated Identity.
# =============================================================================
data "aws_caller_identity" "current" {}
data "aws_partition" "current" {}

locals {
  p          = var.name_prefix
  account_id = data.aws_caller_identity.current.account_id
  tags = {
    project     = "nexo-global"
    environment = var.environment
    cost_center = "utech"
    managed_by  = "terraform"
    owner       = var.owner
    initiative  = "shared"
  }

  # --- Convenciones GCP (deterministas: evita dependencias circulares entre stacks)
  gcp_ready        = var.gcp_enabled && var.gcp_project_id != "" && var.gcp_project_number != ""
  gcp_wif_audience = local.gcp_ready ? "//iam.googleapis.com/projects/${var.gcp_project_number}/locations/global/workloadIdentityPools/${var.gcp_wif_pool_id}/providers/${var.gcp_wif_provider_id}" : ""
  gcp_sa           = { for k in ["aws-publisher", "aws-integration", "aws-observability"] : k => local.gcp_ready ? "${var.gcp_sa_prefix}-${k}@${var.gcp_project_id}.iam.gserviceaccount.com" : "" }
  # Cloud Run URL determinista: https://SERVICIO-NUMERO_PROYECTO.REGION.run.app
  gcp_run_url = { for s in ["api-e360", "api-evidence", "risk-engine"] : s => local.gcp_ready ? "https://${local.p}-${s}-${var.gcp_project_number}.${var.gcp_region}.run.app" : "" }

  azure_payments_url = var.azure_payments_url_override != "" ? var.azure_payments_url_override : (var.azure_app_name != "" ? "https://${var.azure_app_name}.azurewebsites.net" : "")

  jwt_issuer   = var.auth_mode == "mock" ? "https://idp.${local.p}.mock" : var.entra_issuer
  jwt_audience = var.auth_mode == "mock" ? "api://${local.p}" : var.entra_audience
}

# ---------------------------------------------------------------- Paquete Lambda
data "archive_file" "lambda" {
  type        = "zip"
  source_dir  = "${path.module}/../../../aws/src"
  output_path = "${path.module}/.build/nexo-lambda.zip"
  excludes    = ["**/__pycache__/**", "**/*.pyc"]
}

# ---------------------------------------------------------------- Secretos
resource "tls_private_key" "idp" {
  algorithm = "RSA"
  rsa_bits  = 2048
}

resource "random_password" "demo" {
  length      = 14
  special     = false
  min_upper   = 2
  min_lower   = 2
  min_numeric = 2
}

resource "random_password" "webhook_hmac" {
  length  = 48
  special = false
}

resource "random_password" "azure_payments_key" {
  length  = 40
  special = false
}

resource "random_password" "azure_integration_key" {
  length  = 40
  special = false
}

resource "aws_secretsmanager_secret" "idp" {
  name                    = "${local.p}/idp-mock"
  description             = "Clave privada RS256 del IdP de demo y contraseña de cuentas ficticias (AUTH_MODE=mock)"
  recovery_window_in_days = 0
}

resource "aws_secretsmanager_secret_version" "idp" {
  secret_id = aws_secretsmanager_secret.idp.id
  secret_string = jsonencode({
    privateKeyPem = tls_private_key.idp.private_key_pem
    demoPassword  = random_password.demo.result
  })
}

resource "aws_secretsmanager_secret" "integration" {
  name                    = "${local.p}/integration"
  description             = "HMAC del webhook de pagos y API keys de integración con Azure"
  recovery_window_in_days = 0
}

resource "aws_secretsmanager_secret_version" "integration" {
  secret_id = aws_secretsmanager_secret.integration.id
  secret_string = jsonencode({
    webhookHmacSecret      = random_password.webhook_hmac.result
    azurePaymentsApiKey    = random_password.azure_payments_key.result
    azureIntegrationApiKey = random_password.azure_integration_key.result
  })
}
