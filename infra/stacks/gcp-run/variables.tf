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
variable "state_bucket" { type = string }
variable "aws_region" {
  type    = string
  default = "us-east-1"
}
variable "image" {
  description = "Imagen con digest inmutable (scripts/build-gcp-image.sh la publica y la imprime)."
  type        = string
  validation {
    condition     = can(regex("@sha256:[a-f0-9]{64}$", var.image))
    error_message = "Use una imagen por digest (@sha256:...), no por tag."
  }
}
variable "max_instances" {
  type    = number
  default = 2
}
variable "azure_enabled" {
  type    = bool
  default = true
}
variable "scheduler_paused" {
  type    = bool
  default = false
}
variable "ingest_schedule" {
  type    = string
  default = "0 */6 * * *"
}
variable "evidence_schedule" {
  type    = string
  default = "30 */6 * * *"
}
variable "risk_schedule" {
  type    = string
  default = "*/30 * * * *"
}
