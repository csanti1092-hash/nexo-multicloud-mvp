variable "region" {
  type    = string
  default = "us-east-1"
}
variable "name_prefix" {
  description = "Prefijo de recursos (minúsculas, guiones)."
  type        = string
  default     = "nexo-demo"
}
variable "environment" {
  type    = string
  default = "demo"
}
variable "owner" {
  type    = string
  default = "architecture-team"
}
variable "unique_suffix" {
  description = "Sufijo único (output del bootstrap) para nombres globales (S3)."
  type        = string
}

# ---------------------------------------------------------------- Negocio / demo
variable "default_term" {
  type    = string
  default = "2027-I"
}
variable "reservation_ttl_seconds" {
  type    = number
  default = 120
}
variable "payment_timeout_seconds" {
  description = "Espera máxima del callback de pago en la SAGA (> TTL de reserva)."
  type        = number
  default     = 180
}
variable "registration_timeout_seconds" {
  description = "Espera máxima del resultado de registro antes de MANUAL_REVIEW."
  type        = number
  default     = 240
}
variable "token_ttl_seconds" {
  type    = number
  default = 600
}
variable "auth_mode" {
  description = "mock (IdP de prueba RS256) | entra (requiere App Registration en el tenant)."
  type        = string
  default     = "mock"
  validation {
    condition     = contains(["mock", "entra"], var.auth_mode)
    error_message = "auth_mode debe ser mock o entra."
  }
}
variable "entra_issuer" {
  type    = string
  default = ""
}
variable "entra_audience" {
  type    = string
  default = ""
}
variable "entra_jwks_json" {
  description = "JWKS del tenant (sólo auth_mode=entra)."
  type        = string
  default     = ""
}

# ---------------------------------------------------------------- Pagos (Azure)
variable "payments_provider" {
  description = "azure (App Service en el RG) | aws-mock (contingencia con el mismo contrato)."
  type        = string
  default     = "azure"
  validation {
    condition     = contains(["azure", "aws-mock"], var.payments_provider)
    error_message = "payments_provider debe ser azure o aws-mock."
  }
}
variable "azure_app_name" {
  description = "Nombre del App Service (URL determinista https://<nombre>.azurewebsites.net)."
  type        = string
  default     = ""
}
variable "azure_payments_url_override" {
  type    = string
  default = ""
}

# ---------------------------------------------------------------- GCP (convención de nombres)
variable "gcp_enabled" {
  type    = bool
  default = true
}
variable "gcp_project_id" {
  type    = string
  default = ""
}
variable "gcp_project_number" {
  type    = string
  default = ""
}
variable "gcp_region" {
  type    = string
  default = "us-central1"
}
variable "gcp_wif_pool_id" {
  type    = string
  default = "nexo-aws-pool"
}
variable "gcp_wif_provider_id" {
  type    = string
  default = "nexo-aws"
}
variable "gcp_sa_prefix" {
  description = "Prefijo de cuentas de servicio GCP (debe coincidir con el stack gcp-base)."
  type        = string
  default     = "nx"
}
variable "gcp_topic_e360" {
  type    = string
  default = "nexo-estudiante360"
}

# ---------------------------------------------------------------- Operación / FinOps
variable "log_retention_days" {
  type    = number
  default = 7
}
variable "api_throttle_rate" {
  type    = number
  default = 20
}
variable "api_throttle_burst" {
  type    = number
  default = 40
}
variable "registration_max_concurrency" {
  description = "PAT06: concurrencia máxima del consumidor de SQS Registro (mínimo 2)."
  type        = number
  default     = 2
}
variable "enable_api_access_logs" {
  description = "Requiere fijar el rol de CloudWatch a nivel de cuenta para API Gateway."
  type        = bool
  default     = true
}
variable "budget_amount_usd" {
  type    = number
  default = 20
}
variable "budget_emails" {
  type    = list(string)
  default = []
}
variable "enable_budget" {
  type    = bool
  default = true
}
variable "alarm_email" {
  type    = string
  default = ""
}
variable "adot_layer_arn" {
  description = "Opcional: capa ADOT Python (OpenTelemetry). Vacío = X-Ray nativo."
  type        = string
  default     = ""
}
variable "budget_status_note" {
  description = "Estado declarado de presupuestos GCP/Azure para el panel FinOps."
  type        = map(string)
  default = {
    gcp   = "Ver output del stack gcp-base (requiere billing.budgets en la cuenta de facturación)"
    azure = "Ver output del stack azure (presupuesto a nivel de Resource Group)"
  }
}
