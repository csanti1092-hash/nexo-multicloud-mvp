# =============================================================================
# Stack Azure · Pagos Digitales (SUP-02) + Atención y Reclamos (mocks con estado)
# Restricción real: sólo un Resource Group EXISTENTE en una suscripción compartida
# (rol Contributor a nivel RG). Por eso:
#  - NO se crea el RG (data source) y NO se registran resource providers
#    (resource_provider_registrations = "none").
#  - NO se crean role assignments (Contributor no puede): la app usa connection
#    string de Storage en app settings (ver ADR-005) en lugar de Managed Identity+RBAC.
#  - Entra ID App Registration fuera de alcance salvo permisos de directorio (AUTH_MODE=mock).
# =============================================================================
terraform {
  required_version = ">= 1.10"
  required_providers {
    azurerm = { source = "hashicorp/azurerm", version = "~> 4.0" }
  }
  backend "s3" {}
}

provider "azurerm" {
  features {}
  subscription_id                 = var.subscription_id
  resource_provider_registrations = "none"
  storage_use_azuread             = false
}

data "terraform_remote_state" "aws" {
  backend = "s3"
  config  = { bucket = var.state_bucket, key = "aws/terraform.tfstate", region = var.aws_region }
}

data "azurerm_resource_group" "rg" {
  name = var.resource_group_name
}

locals {
  aws      = data.terraform_remote_state.aws.outputs
  location = var.location != "" ? var.location : data.azurerm_resource_group.rg.location
  tags = { project = "nexo-global", environment = var.environment, cost_center = "utech", managed_by = "terraform",
  owner = "architecture-team", initiative = "i01" }
  # Nombres globales únicos y válidos (storage: 3-24 minúsculas/dígitos)
  app_name     = "${var.name_prefix}-pagos-${var.unique_suffix}"
  storage_name = substr(replace("${var.name_prefix}pay${var.unique_suffix}", "-", ""), 0, 24)
}

resource "azurerm_storage_account" "ledger" {
  name                            = local.storage_name
  resource_group_name             = data.azurerm_resource_group.rg.name
  location                        = local.location
  account_tier                    = "Standard"
  account_replication_type        = "LRS"
  min_tls_version                 = "TLS1_2"
  https_traffic_only_enabled      = true
  allow_nested_items_to_be_public = false
  shared_access_key_enabled       = true # requerido por la connection string (sin RBAC disponible)
  tags                            = local.tags
}

resource "azurerm_log_analytics_workspace" "law" {
  count               = var.enable_monitoring ? 1 : 0
  name                = "${var.name_prefix}-law-${var.unique_suffix}"
  resource_group_name = data.azurerm_resource_group.rg.name
  location            = local.location
  sku                 = "PerGB2018"
  retention_in_days   = 30
  daily_quota_gb      = var.log_daily_quota_gb # control de costo
  tags                = local.tags
}

resource "azurerm_application_insights" "ai" {
  count                = var.enable_monitoring ? 1 : 0
  name                 = "${var.name_prefix}-appi-${var.unique_suffix}"
  resource_group_name  = data.azurerm_resource_group.rg.name
  location             = local.location
  workspace_id         = azurerm_log_analytics_workspace.law[0].id
  application_type     = "web"
  daily_data_cap_in_gb = var.log_daily_quota_gb
  tags                 = local.tags
}

resource "azurerm_service_plan" "plan" {
  name                = "${var.name_prefix}-plan-${var.unique_suffix}"
  resource_group_name = data.azurerm_resource_group.rg.name
  location            = local.location
  os_type             = "Linux"
  sku_name            = var.app_service_sku # F1 gratuito; B1 si la cuota F1 de la suscripción está agotada
  tags                = local.tags
}

resource "azurerm_linux_web_app" "payments" {
  name                    = local.app_name
  resource_group_name     = data.azurerm_resource_group.rg.name
  location                = local.location
  service_plan_id         = azurerm_service_plan.plan.id
  https_only              = true
  client_affinity_enabled = false

  site_config {
    always_on           = var.app_service_sku == "F1" ? false : true
    ftps_state          = "Disabled"
    minimum_tls_version = "1.2"
    http2_enabled       = true
    # Health check sólo en planes pagos (en F1 no hay múltiples instancias que desalojar)
    health_check_path                 = var.app_service_sku == "F1" ? null : "/healthz"
    health_check_eviction_time_in_min = var.app_service_sku == "F1" ? null : 10
    app_command_line                  = "gunicorn --bind=0.0.0.0:8000 --workers 1 --threads 4 --timeout 60 app:app"
    application_stack { python_version = "3.12" }
  }

  app_settings = merge({
    SCM_DO_BUILD_DURING_DEPLOYMENT = "true"
    WEBSITES_PORT                  = "8000"
    TABLES_CONNECTION_STRING       = azurerm_storage_account.ledger.primary_connection_string
    PAYMENTS_API_KEY               = local.aws.azure_payments_api_key
    INTEGRATION_API_KEY            = local.aws.azure_integration_api_key
    WEBHOOK_URL                    = local.aws.webhook_url
    WEBHOOK_HMAC_SECRET            = local.aws.webhook_hmac_secret
    ENVIRONMENT                    = var.environment
    }, var.enable_monitoring ? {
    APPLICATIONINSIGHTS_CONNECTION_STRING = azurerm_application_insights.ai[0].connection_string
    OTEL_SERVICE_NAME                     = "azure-pagos-digitales"
  } : {})

  logs {
    detailed_error_messages = false
    failed_request_tracing  = false
    http_logs {
      file_system {
        retention_in_days = 3
        retention_in_mb   = 35
      }
    }
  }
  tags = local.tags
}

resource "azurerm_consumption_budget_resource_group" "rg" {
  count             = var.enable_budget && length(var.budget_emails) > 0 ? 1 : 0
  name              = "${var.name_prefix}-budget"
  resource_group_id = data.azurerm_resource_group.rg.id
  amount            = var.budget_amount_usd
  time_grain        = "Monthly"
  time_period {
    start_date = formatdate("YYYY-MM-01'T'00:00:00Z", plantimestamp())
  }
  dynamic "notification" {
    for_each = [50, 80, 100]
    content {
      enabled        = true
      threshold      = notification.value
      operator       = "GreaterThan"
      threshold_type = notification.value == 100 ? "Forecasted" : "Actual"
      contact_emails = var.budget_emails
    }
  }
  lifecycle { ignore_changes = [time_period] }
}
