# ---------------------------------------------------------------- Step Functions Standard (PAT02 SAGA)
data "aws_iam_policy_document" "sfn_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["states.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [local.account_id]
    }
  }
}

resource "aws_iam_role" "sfn" {
  name               = "${local.p}-sfn-saga"
  assume_role_policy = data.aws_iam_policy_document.sfn_assume.json
  tags               = { initiative = "i01" }
}

data "aws_iam_policy_document" "sfn" {
  statement {
    sid       = "InvokeSagaTasks"
    actions   = ["lambda:InvokeFunction"]
    resources = [for k in ["reservations", "payments", "registration"] : module.fn[k].arn]
  }
  statement {
    sid       = "XRay"
    actions   = ["xray:PutTraceSegments", "xray:PutTelemetryRecords", "xray:GetSamplingRules", "xray:GetSamplingTargets"]
    resources = ["*"]
  }
  statement {
    sid = "LogsDelivery" # requisito del servicio para logging de Step Functions (no admite recurso específico)
    actions = ["logs:CreateLogDelivery", "logs:GetLogDelivery", "logs:UpdateLogDelivery", "logs:DeleteLogDelivery",
    "logs:ListLogDeliveries", "logs:PutResourcePolicy", "logs:DescribeResourcePolicies", "logs:DescribeLogGroups"]
    resources = ["*"]
  }
}

resource "aws_iam_role_policy" "sfn" {
  name   = "saga-least-privilege"
  role   = aws_iam_role.sfn.id
  policy = data.aws_iam_policy_document.sfn.json
}

resource "aws_cloudwatch_log_group" "sfn" {
  name              = "/aws/vendedlogs/states/${local.p}-enrollment-saga"
  retention_in_days = var.log_retention_days
  tags              = { initiative = "i01" }
}

resource "aws_sfn_state_machine" "saga" {
  name     = "${local.p}-enrollment-saga"
  type     = "STANDARD"
  role_arn = aws_iam_role.sfn.arn
  definition = templatefile("${path.module}/../../../aws/statemachine/enrollment_saga.asl.json", {
    reservations_fn              = module.fn["reservations"].arn
    payments_fn                  = module.fn["payments"].arn
    registration_fn              = module.fn["registration"].arn
    payment_timeout_seconds      = var.payment_timeout_seconds
    registration_timeout_seconds = var.registration_timeout_seconds
  })
  tracing_configuration { enabled = true }
  logging_configuration {
    log_destination        = "${aws_cloudwatch_log_group.sfn.arn}:*"
    include_execution_data = false # nunca registrar taskToken ni payloads
    level                  = "ERROR"
  }
  tags       = { initiative = "i01" }
  depends_on = [aws_iam_role_policy.sfn]
}

# ---------------------------------------------------------------- EventBridge (PAT03/PAT05)
resource "aws_cloudwatch_event_bus" "domain" {
  name = "${local.p}-domain-events"
  tags = { initiative = "i01" }
}

locals {
  rules = {
    callback = ["PaymentConfirmed", "PaymentRejected", "RegistrationResult"]
    cqrs     = ["ReservationCreated", "ReservationReleased", "EnrollmentConfirmed"]
    lms      = ["EnrollmentConfirmed"]
    trace    = null # todos los eventos de dominio
    gcp      = ["EnrollmentConfirmed", "EnrollmentRejected", "PaymentConfirmed", "PaymentRefunded"]
  }
}

resource "aws_cloudwatch_event_rule" "to_queue" {
  for_each       = local.rules
  name           = "${local.p}-to-${each.key}"
  event_bus_name = aws_cloudwatch_event_bus.domain.name
  event_pattern = jsonencode(merge({ source = [{ prefix = "nexo." }] },
  each.value == null ? {} : { "detail-type" = each.value }))
  tags = { initiative = each.key == "gcp" ? "i02" : "i01" }
}

resource "aws_cloudwatch_event_target" "to_queue" {
  for_each       = local.rules
  rule           = aws_cloudwatch_event_rule.to_queue[each.key].name
  event_bus_name = aws_cloudwatch_event_bus.domain.name
  arn            = module.queue[each.key].arn
  retry_policy {
    maximum_event_age_in_seconds = 3600
    maximum_retry_attempts       = 10
  }
  dead_letter_config {
    arn = module.queue[each.key].dlq_arn
  }
}

data "aws_iam_policy_document" "queue_from_events" {
  for_each = { for pair in setproduct(keys(local.rules), ["main", "dlq"]) : "${pair[0]}-${pair[1]}" => { rule = pair[0], kind = pair[1] } }
  statement {
    actions   = ["sqs:SendMessage"]
    resources = [each.value.kind == "main" ? module.queue[each.value.rule].arn : module.queue[each.value.rule].dlq_arn]
    principals {
      type        = "Service"
      identifiers = ["events.amazonaws.com"]
    }
    condition {
      test     = "ArnEquals"
      variable = "aws:SourceArn"
      values   = [aws_cloudwatch_event_rule.to_queue[each.value.rule].arn]
    }
  }
}

resource "aws_sqs_queue_policy" "from_events" {
  for_each  = data.aws_iam_policy_document.queue_from_events
  queue_url = endswith(each.key, "-main") ? module.queue[trimsuffix(each.key, "-main")].url : module.queue[trimsuffix(each.key, "-dlq")].dlq_url
  policy    = each.value.json
}
