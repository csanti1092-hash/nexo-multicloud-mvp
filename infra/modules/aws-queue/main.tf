# Cola SQS + DLQ con redrive (maxReceiveCount), cifrado SSE-SQS y alarma DLQ>0.
terraform {
  required_version = ">= 1.10"
  required_providers {
    aws = { source = "hashicorp/aws", version = "~> 6.0" }
  }
}

variable "name" { type = string }
variable "visibility_timeout_seconds" {
  type    = number
  default = 60
}
variable "max_receive_count" {
  type    = number
  default = 5
}
variable "retention_seconds" {
  type    = number
  default = 345600 # 4 días
}
variable "alarm_actions" {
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

resource "aws_sqs_queue" "dlq" {
  name                      = "${var.name}-dlq"
  message_retention_seconds = 1209600 # 14 días para análisis y redrive controlado
  sqs_managed_sse_enabled   = true
  tags                      = merge(var.tags, { initiative = var.initiative })
}

resource "aws_sqs_queue" "this" {
  name                       = var.name
  visibility_timeout_seconds = var.visibility_timeout_seconds
  message_retention_seconds  = var.retention_seconds
  sqs_managed_sse_enabled    = true
  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.dlq.arn
    maxReceiveCount     = var.max_receive_count
  })
  tags = merge(var.tags, { initiative = var.initiative })
}

resource "aws_sqs_queue_redrive_allow_policy" "dlq" {
  queue_url = aws_sqs_queue.dlq.id
  redrive_allow_policy = jsonencode({
    redrivePermission = "byQueue"
    sourceQueueArns   = [aws_sqs_queue.this.arn]
  })
}

resource "aws_cloudwatch_metric_alarm" "dlq" {
  alarm_name          = "${var.name}-dlq-not-empty"
  alarm_description   = "PAT16: mensajes en DLQ (${var.name}). Ver runbook docs/09-runbook-despliegue.md#redrive"
  namespace           = "AWS/SQS"
  metric_name         = "ApproximateNumberOfMessagesVisible"
  dimensions          = { QueueName = aws_sqs_queue.dlq.name }
  statistic           = "Maximum"
  period              = 60
  evaluation_periods  = 1
  threshold           = 0
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = var.alarm_actions
  tags                = merge(var.tags, { initiative = var.initiative })
}

output "arn" { value = aws_sqs_queue.this.arn }
output "url" { value = aws_sqs_queue.this.id }
output "name" { value = aws_sqs_queue.this.name }
output "dlq_arn" { value = aws_sqs_queue.dlq.arn }
output "dlq_url" { value = aws_sqs_queue.dlq.id }
output "dlq_name" { value = aws_sqs_queue.dlq.name }
