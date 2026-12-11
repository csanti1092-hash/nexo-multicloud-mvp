variable "subscription_id" { type = string }
variable "resource_group_name" {
  description = "Resource Group EXISTENTE asignado (no se crea)."
  type        = string
  default     = "rg-prg-arq-multinube"
}
variable "location" {
  description = "Vacío = región del Resource Group."
  type        = string
  default     = ""
}
variable "name_prefix" {
  type    = string
  default = "nexo-demo"
}
variable "environment" {
  type    = string
  default = "demo"
}
variable "unique_suffix" { type = string }
variable "state_bucket" { type = string }
variable "aws_region" {
  type    = string
  default = "us-east-1"
}
variable "app_service_sku" {
  type    = string
  default = "F1"
  validation {
    condition     = contains(["F1", "B1"], var.app_service_sku)
    error_message = "Use F1 (gratuito) o B1 (si la cuota F1 está agotada)."
  }
}
variable "enable_monitoring" {
  type    = bool
  default = true
}
variable "log_daily_quota_gb" {
  type    = number
  default = 0.1
}
variable "enable_budget" {
  description = "Presupuesto a nivel RG (requiere Microsoft.Consumption/budgets/write en el RG)."
  type        = bool
  default     = true
}
variable "budget_amount_usd" {
  type    = number
  default = 10
}
variable "budget_emails" {
  type    = list(string)
  default = []
}
