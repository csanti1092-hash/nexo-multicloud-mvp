variable "project_id" { type = string }
variable "region" {
  type    = string
  default = "us-central1"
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
variable "sa_prefix" {
  description = "Prefijo de cuentas de servicio (6-30 caracteres en total). Debe coincidir con el stack aws."
  type        = string
  default     = "nx"
}
variable "state_bucket" { type = string }
variable "aws_region" {
  type    = string
  default = "us-east-1"
}

# ---------------------------------------------------------------- Flags por permisos (proyecto compartido)
variable "manage_apis" {
  description = "Habilitar APIs (serviceusage.services.enable). false si ya están habilitadas por el admin."
  type        = bool
  default     = true
}
variable "manage_project_iam" {
  description = "Crear bindings a nivel de proyecto (datastore.user, cloudtrace.agent, logging.viewer)."
  type        = bool
  default     = true
}
variable "create_wif" {
  description = "Crear pool/provider WIF (iam.workloadIdentityPoolAdmin). false = usar pool existente creado por el admin."
  type        = bool
  default     = true
}
variable "wif_pool_id" {
  type    = string
  default = "nexo-aws-pool"
}
variable "wif_provider_id" {
  type    = string
  default = "nexo-aws"
}
variable "create_firestore_database" {
  description = "Crear base de datos Firestore nombrada (no toca la (default) del proyecto compartido)."
  type        = bool
  default     = true
}
variable "firestore_location" {
  description = "Ubicación Firestore (p.ej. nam5 multi-región o us-east1). Validar disponibilidad."
  type        = string
  default     = "nam5"
}
variable "custody_retention_seconds" {
  description = "Retención de demo del bucket de custodia (1 día). Sin bloqueo."
  type        = number
  default     = 86400
}
variable "enable_signed_urls" {
  description = "Autorizar signBlob sobre la propia SA para URLs firmadas V4 (alternativa: descarga proxy)."
  type        = bool
  default     = true
}
variable "aws_federation_audience" {
  description = "Audiencia del ID token Google que AWS STS acepta para los Jobs."
  type        = string
  default     = "nexo-aws-federation"
}
