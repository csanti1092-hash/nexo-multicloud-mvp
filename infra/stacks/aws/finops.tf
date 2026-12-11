# ---------------------------------------------------------------- FinOps y observabilidad (AC23)
resource "aws_budgets_budget" "monthly" {
  count        = var.enable_budget ? 1 : 0
  name         = "${local.p}-monthly"
  budget_type  = "COST"
  limit_amount = tostring(var.budget_amount_usd)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  dynamic "notification" {
    for_each = length(var.budget_emails) == 0 ? [] : [50, 80, 100]
    content {
      comparison_operator        = "GREATER_THAN"
      threshold                  = notification.value
      threshold_type             = "PERCENTAGE"
      notification_type          = notification.value == 100 ? "FORECASTED" : "ACTUAL"
      subscriber_email_addresses = var.budget_emails
    }
  }
  # Un presupuesto NO es un tope: el control real es throttling, concurrencia máxima y destroy.
}

resource "aws_cloudwatch_dashboard" "ops" {
  dashboard_name = "${local.p}-operations"
  dashboard_body = jsonencode({
    widgets = [
      { type = "metric", x = 0, y = 0, width = 12, height = 6, properties = {
        title = "Negocio (EMF)", region = var.region, stat = "Sum", period = 60, view = "timeSeries",
        metrics = [for m in ["enrollment_requests", "enrollment_completed", "payment_captures", "duplicate_suppressed", "registration_retries", "registration_errors"] :
        [{ expression = "SEARCH('{NexoGlobal/MVP,environment,initiative,outcome} MetricName=\"${m}\"', 'Sum', 60)", id = replace(m, "_", ""), label = m }]]
      } },
      { type = "metric", x = 12, y = 0, width = 12, height = 6, properties = {
        title   = "DLQ (mensajes visibles)", region = var.region, stat = "Maximum", period = 60,
        metrics = [for k, q in module.queue : ["AWS/SQS", "ApproximateNumberOfMessagesVisible", "QueueName", q.dlq_name]]
      } },
      { type = "metric", x = 0, y = 6, width = 12, height = 6, properties = {
        title = "Step Functions SAGA", region = var.region, stat = "Sum", period = 60,
        metrics = [for m in ["ExecutionsStarted", "ExecutionsSucceeded", "ExecutionsFailed", "ExecutionsTimedOut"] :
        ["AWS/States", m, "StateMachineArn", aws_sfn_state_machine.saga.arn]]
      } },
      { type = "metric", x = 12, y = 6, width = 12, height = 6, properties = {
        title = "API Gateway", region = var.region, stat = "Sum", period = 60,
        metrics = [["AWS/ApiGateway", "Count", "ApiName", aws_api_gateway_rest_api.api.name, "Stage", var.environment],
        [".", "4XXError", ".", ".", ".", "."], [".", "5XXError", ".", ".", ".", "."]]
      } },
    ]
  })
}

resource "aws_cloudwatch_metric_alarm" "saga_failures" {
  alarm_name          = "${local.p}-saga-failed-or-timedout"
  namespace           = "AWS/States"
  metric_name         = "ExecutionsFailed"
  dimensions          = { StateMachineArn = aws_sfn_state_machine.saga.arn }
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 0
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = var.alarm_email == "" ? [] : [aws_sns_topic.alarms[0].arn]
}
