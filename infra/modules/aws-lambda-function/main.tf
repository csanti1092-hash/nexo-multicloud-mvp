# Función Lambda con rol propio de mínimo privilegio, log group con retención,
# X-Ray activo y etiquetas. Usado por todas las funciones del stack AWS.
terraform {
  required_version = ">= 1.10"
  required_providers {
    aws = { source = "hashicorp/aws", version = "~> 6.0" }
  }
}

variable "name" { type = string }
variable "handler" { type = string }
variable "description" {
  type    = string
  default = ""
}
variable "filename" { type = string }
variable "source_code_hash" { type = string }
variable "runtime" {
  type    = string
  default = "python3.12"
}
variable "timeout" {
  type    = number
  default = 10
}
variable "memory_size" {
  type    = number
  default = 256
}
variable "environment" {
  type    = map(string)
  default = {}
}
variable "statements" {
  description = "Declaraciones IAM adicionales (acciones y recursos exactos)."
  type = list(object({
    actions   = list(string)
    resources = list(string)
  }))
  default = []
}
variable "reserved_concurrency" {
  description = "-1 = sin reserva. Cuentas nuevas/Free Tier suelen tener límite 10: no reservar."
  type        = number
  default     = -1
}
variable "log_retention_days" {
  type    = number
  default = 7
}
variable "layers" {
  type    = list(string)
  default = []
}
variable "initiative" {
  type    = string
  default = "i01"
}
variable "tags" {
  type    = map(string)
  default = {}
}

data "aws_iam_policy_document" "assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "this" {
  name               = var.name
  assume_role_policy = data.aws_iam_policy_document.assume.json
  tags               = merge(var.tags, { initiative = var.initiative })
}

resource "aws_cloudwatch_log_group" "this" {
  name              = "/aws/lambda/${var.name}"
  retention_in_days = var.log_retention_days
  tags              = merge(var.tags, { initiative = var.initiative })
}

data "aws_iam_policy_document" "inline" {
  statement {
    sid       = "Logs"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.this.arn}:*"]
  }
  statement {
    sid       = "XRay"
    actions   = ["xray:PutTraceSegments", "xray:PutTelemetryRecords"]
    resources = ["*"]
  }
  dynamic "statement" {
    for_each = var.statements
    content {
      actions   = statement.value.actions
      resources = statement.value.resources
    }
  }
}

resource "aws_iam_role_policy" "this" {
  name   = "least-privilege"
  role   = aws_iam_role.this.id
  policy = data.aws_iam_policy_document.inline.json
}

resource "aws_lambda_function" "this" {
  function_name                  = var.name
  description                    = var.description
  role                           = aws_iam_role.this.arn
  handler                        = var.handler
  runtime                        = var.runtime
  filename                       = var.filename
  source_code_hash               = var.source_code_hash
  timeout                        = var.timeout
  memory_size                    = var.memory_size
  architectures                  = ["x86_64"]
  reserved_concurrent_executions = var.reserved_concurrency
  layers                         = var.layers

  environment {
    variables = merge({ SERVICE_NAME = var.name, INITIATIVE = var.initiative }, var.environment)
  }
  tracing_config {
    mode = "Active"
  }
  logging_config {
    log_format = "Text"
    log_group  = aws_cloudwatch_log_group.this.name
  }
  tags       = merge(var.tags, { initiative = var.initiative })
  depends_on = [aws_iam_role_policy.this, aws_cloudwatch_log_group.this]
}

output "arn" { value = aws_lambda_function.this.arn }
output "name" { value = aws_lambda_function.this.function_name }
output "invoke_arn" { value = aws_lambda_function.this.invoke_arn }
output "role_arn" { value = aws_iam_role.this.arn }
output "role_name" { value = aws_iam_role.this.name }
