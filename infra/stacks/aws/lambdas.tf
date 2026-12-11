# ---------------------------------------------------------------- Funciones (un paquete, handlers separados)
locals {
  common_env = merge(local.tables, {
    ENVIRONMENT      = var.environment
    NAME_PREFIX      = local.p
    DEFAULT_TERM     = var.default_term
    METRIC_NAMESPACE = "NexoGlobal/MVP"
  })
  ddb_rw    = ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem", "dynamodb:ConditionCheckItem"]
  sqs_poll  = ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:GetQueueAttributes", "sqs:ChangeMessageVisibility"]
  tl_put    = { actions = ["dynamodb:PutItem"], resources = [local.arn.timeline] }
  mock_api  = "arn:${data.aws_partition.current.partition}:execute-api:${var.region}:${local.account_id}:${aws_api_gateway_rest_api.api.id}/*/*/mock/*"
  sfn_arn   = "arn:${data.aws_partition.current.partition}:states:${var.region}:${local.account_id}:stateMachine:${local.p}-enrollment-saga"
  adapters  = ["arn:${data.aws_partition.current.partition}:lambda:${var.region}:${local.account_id}:function:${local.p}-api-academica", "arn:${data.aws_partition.current.partition}:lambda:${var.region}:${local.account_id}:function:${local.p}-api-pagos"]
  api_base  = "https://${aws_api_gateway_rest_api.api.id}.execute-api.${var.region}.amazonaws.com/${var.environment}"
  adapt_env = { API_ACADEMICA_FN = "${local.p}-api-academica", API_PAGOS_FN = "${local.p}-api-pagos" }
  gcp_env = {
    GCP_PROJECT_ID       = var.gcp_project_id
    GCP_REGION           = var.gcp_region
    GCP_WIF_AUDIENCE     = local.gcp_wif_audience
    GCP_PUBLISHER_SA     = local.gcp_sa["aws-publisher"]
    GCP_INTEGRATION_SA   = local.gcp_sa["aws-integration"]
    GCP_OBSERVABILITY_SA = local.gcp_sa["aws-observability"]
    GCP_TOPIC_E360       = var.gcp_topic_e360
    GCP_E360_URL         = local.gcp_run_url["api-e360"]
    GCP_EVIDENCE_URL     = local.gcp_run_url["api-evidence"]
    GCP_RISK_URL         = local.gcp_run_url["risk-engine"]
    GCP_JOB_INGEST       = local.gcp_ready ? "${local.p}-job-ingest" : ""
    GCP_JOB_EVIDENCE     = local.gcp_ready ? "${local.p}-job-evidence" : ""
  }

  functions = {
    authorizer = {
      handler = "nexo.handlers.authorizer.handler", initiative = "shared", timeout = 5
      env = { JWT_ISSUER = local.jwt_issuer, JWT_AUDIENCE = local.jwt_audience,
      JWT_PUBLIC_KEY_PEM = tls_private_key.idp.public_key_pem, JWKS_JSON = var.entra_jwks_json }
      statements = []
    }
    idp = {
      handler = "nexo.handlers.idp.handler", initiative = "shared", timeout = 10
      env = { IDP_SECRET_ARN = aws_secretsmanager_secret.idp.arn, IDP_ISSUER = local.jwt_issuer,
      IDP_AUDIENCE = local.jwt_audience, TOKEN_TTL_SECONDS = tostring(var.token_ttl_seconds) }
      statements = [{ actions = ["secretsmanager:GetSecretValue"], resources = [aws_secretsmanager_secret.idp.arn] }]
    }
    offer = {
      handler    = "nexo.handlers.offer.handler", initiative = "i01", timeout = 10, env = {}
      statements = [{ actions = ["dynamodb:Query"], resources = [local.arn.offer] }, local.tl_put]
    }
    enrollments = {
      handler = "nexo.handlers.enrollments.handler", initiative = "i01", timeout = 15
      env     = merge(local.adapt_env, { STATE_MACHINE_ARN = local.sfn_arn })
      statements = [
        { actions = concat(local.ddb_rw, ["dynamodb:Query"]), resources = [local.arn.txn, "${local.arn.txn}/index/GSI1"] },
        { actions = ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem", "dynamodb:DeleteItem"], resources = [local.arn.idempotency] },
        { actions = ["dynamodb:GetItem"], resources = [local.arn.mock] },
        { actions = ["dynamodb:PutItem"], resources = [local.arn.timeline] },
        { actions = ["states:StartExecution"], resources = [local.sfn_arn] },
        { actions = ["lambda:InvokeFunction"], resources = local.adapters },
      ]
    }
    reservations = {
      handler = "nexo.handlers.saga_reservations.handler", initiative = "i01", timeout = 20
      env     = merge(local.adapt_env, { RESERVATION_TTL_SECONDS = tostring(var.reservation_ttl_seconds) })
      statements = [
        { actions = local.ddb_rw, resources = [local.arn.txn] }, local.tl_put,
        { actions = ["lambda:InvokeFunction"], resources = local.adapters },
      ]
    }
    payments = {
      handler = "nexo.handlers.saga_payments.handler", initiative = "i01", timeout = 20
      env     = merge(local.adapt_env, { PAYMENT_TIMEOUT_SECONDS = tostring(var.payment_timeout_seconds) })
      statements = [
        { actions = local.ddb_rw, resources = [local.arn.txn] },
        { actions = ["dynamodb:PutItem"], resources = [local.arn.correlation, local.arn.idempotency, local.arn.timeline] },
        { actions = ["lambda:InvokeFunction"], resources = local.adapters },
        { actions = local.sqs_poll, resources = [module.queue["confirmation"].arn] },
      ]
    }
    registration = {
      handler = "nexo.handlers.saga_registration.handler", initiative = "i01", timeout = 15
      env     = { QUEUE_REGISTRATION_URL = module.queue["registration"].url }
      statements = [
        { actions = local.ddb_rw, resources = [local.arn.txn] },
        { actions = ["dynamodb:PutItem"], resources = [local.arn.correlation, local.arn.idempotency, local.arn.timeline] },
        { actions = ["sqs:SendMessage"], resources = [module.queue["registration"].arn] },
        { actions = local.sqs_poll, resources = [module.queue["result"].arn] },
      ]
    }
    webhook = {
      handler = "nexo.handlers.webhook.handler", initiative = "i01", timeout = 10
      env = { INTEGRATION_SECRET_ARN = aws_secretsmanager_secret.integration.arn,
      QUEUE_CONFIRMATION_URL = module.queue["confirmation"].url }
      statements = [
        { actions = ["secretsmanager:GetSecretValue"], resources = [aws_secretsmanager_secret.integration.arn] },
        { actions = ["sqs:SendMessage"], resources = [module.queue["confirmation"].arn] }, local.tl_put,
      ]
    }
    relay = {
      handler = "nexo.handlers.relay.handler", initiative = "i01", timeout = 30
      env     = { EVENT_BUS_NAME = aws_cloudwatch_event_bus.domain.name }
      statements = [
        { actions = ["events:PutEvents"], resources = [aws_cloudwatch_event_bus.domain.arn] },
        { actions = ["dynamodb:GetRecords", "dynamodb:GetShardIterator", "dynamodb:DescribeStream", "dynamodb:ListStreams"], resources = [aws_dynamodb_table.txn.stream_arn] },
        { actions = ["dynamodb:UpdateItem"], resources = [local.arn.txn] },
        { actions = ["dynamodb:PutItem"], resources = [local.arn.idempotency, local.arn.timeline] },
        { actions = ["dynamodb:GetItem"], resources = [local.arn.mock] },
        { actions = ["sqs:SendMessage"], resources = [aws_sqs_queue.relay_dlq.arn] },
      ]
    }
    callback = {
      handler = "nexo.handlers.callback.handler", initiative = "i01", timeout = 15, env = {}
      statements = [
        { actions = ["dynamodb:GetItem", "dynamodb:UpdateItem"], resources = [local.arn.correlation] }, local.tl_put,
        # SendTask* no admite permisos a nivel de recurso (Service Authorization Reference): requiere "*".
        # Mitigación: el token sólo existe en la tabla correlation, legible únicamente por esta función.
        { actions = ["states:SendTaskSuccess", "states:SendTaskFailure"], resources = ["*"] },
        { actions = local.sqs_poll, resources = [module.queue["callback"].arn] },
      ]
    }
    projector = {
      handler = "nexo.handlers.consumers.projector_handler", initiative = "i01", timeout = 15, env = {}
      statements = [
        { actions = ["dynamodb:UpdateItem"], resources = [local.arn.offer] }, local.tl_put,
        { actions = local.sqs_poll, resources = [module.queue["cqrs"].arn] },
      ]
    }
    trace = {
      handler    = "nexo.handlers.consumers.trace_handler", initiative = "shared", timeout = 15, env = {}
      statements = [local.tl_put, { actions = local.sqs_poll, resources = [module.queue["trace"].arn] }]
    }
    gcp-publisher = {
      handler    = "nexo.handlers.gcp_publisher.handler", initiative = "i02", timeout = 20, env = local.gcp_env
      statements = [local.tl_put, { actions = local.sqs_poll, resources = [module.queue["gcp"].arn] }]
    }
    gcp-integration = {
      handler    = "nexo.handlers.gcp_integration.handler", initiative = "i03", timeout = 25, env = local.gcp_env
      statements = [local.tl_put]
    }
    operations = {
      handler = "nexo.handlers.operations.handler", initiative = "shared", timeout = 20
      env = merge(local.gcp_env, local.adapt_env, {
        EVENT_BUS_NAME     = aws_cloudwatch_event_bus.domain.name
        QUEUE_URLS_JSON    = jsonencode(merge({ for k, q in module.queue : q.name => q.url }, { for k, q in module.queue : q.dlq_name => q.dlq_url }))
        BUDGET_STATUS_JSON = jsonencode(var.budget_status_note)
      })
      statements = [
        { actions = ["dynamodb:Query"], resources = [local.arn.timeline] },
        { actions = ["dynamodb:GetItem", "dynamodb:Scan", "dynamodb:UpdateItem"], resources = [local.arn.txn] },
        { actions = ["events:PutEvents"], resources = [aws_cloudwatch_event_bus.domain.arn] },
        { actions = ["sqs:GetQueueAttributes"], resources = concat([for q in module.queue : q.arn], [for q in module.queue : q.dlq_arn]) },
        { actions = ["budgets:ViewBudget"], resources = ["arn:${data.aws_partition.current.partition}:budgets::${local.account_id}:budget/*"] },
        { actions = ["lambda:InvokeFunction"], resources = [local.adapters[0]] },
      ]
    }
    mocks = {
      handler = "nexo.handlers.mocks.handler", initiative = "shared", timeout = 15, env = {}
      statements = [
        { actions = ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem", "dynamodb:Query", "dynamodb:BatchWriteItem", "dynamodb:ConditionCheckItem"], resources = [local.arn.mock] },
        { actions = ["dynamodb:PutItem", "dynamodb:BatchWriteItem"], resources = [local.arn.offer] }, local.tl_put,
      ]
    }
  }
  # Funciones que llaman a /mock/* (IAM): dependen del ID del API, por eso van en un
  # mapa/módulo separado (evita el ciclo API Gateway <-> Lambda en el grafo de Terraform).
  functions_api = {
    api-academica = {
      handler    = "nexo.handlers.api_academica.handler", initiative = "i01", timeout = 10
      env        = { MOCKS_BASE_URL = local.api_base }
      statements = [{ actions = ["execute-api:Invoke"], resources = [local.mock_api] }, local.tl_put]
    }

    api-pagos = {
      handler = "nexo.handlers.api_pagos.handler", initiative = "i01", timeout = 12
      env = { PAYMENTS_PROVIDER = var.payments_provider, AZURE_PAYMENTS_URL = local.azure_payments_url,
      MOCKS_BASE_URL = local.api_base, INTEGRATION_SECRET_ARN = aws_secretsmanager_secret.integration.arn }
      statements = [
        { actions = ["secretsmanager:GetSecretValue"], resources = [aws_secretsmanager_secret.integration.arn] },
        { actions = ["execute-api:Invoke"], resources = [local.mock_api] }, local.tl_put,
      ]
    }

    registration-processor = {
      handler = "nexo.handlers.registration_processor.handler", initiative = "i01", timeout = 15
      env = { MOCKS_BASE_URL = local.api_base, QUEUE_RESULT_URL = module.queue["result"].url,
      QUEUE_REGISTRATION_URL = module.queue["registration"].url }
      statements = [
        { actions = ["sqs:SendMessage"], resources = [module.queue["result"].arn] },
        { actions = local.sqs_poll, resources = [module.queue["registration"].arn] },
        { actions = ["execute-api:Invoke"], resources = [local.mock_api] }, local.tl_put,
      ]
    }

    lms-integration = {
      handler = "nexo.handlers.consumers.lms_handler", initiative = "i01", timeout = 15
      env     = { MOCKS_BASE_URL = local.api_base }
      statements = [
        { actions = ["execute-api:Invoke"], resources = [local.mock_api] },
        { actions = ["dynamodb:PutItem"], resources = [local.arn.idempotency, local.arn.timeline] },
        { actions = local.sqs_poll, resources = [module.queue["lms"].arn] },
      ]
    }
  }
}

module "fn" {
  source             = "../../modules/aws-lambda-function"
  for_each           = local.functions
  name               = "${local.p}-${each.key}"
  handler            = each.value.handler
  filename           = data.archive_file.lambda.output_path
  source_code_hash   = data.archive_file.lambda.output_base64sha256
  timeout            = each.value.timeout
  environment        = merge(local.common_env, each.value.env)
  statements         = each.value.statements
  initiative         = each.value.initiative
  log_retention_days = var.log_retention_days
  layers             = var.adot_layer_arn == "" ? [] : [var.adot_layer_arn]
  tags               = { component = each.key }
}


module "fn_api" {
  source             = "../../modules/aws-lambda-function"
  for_each           = local.functions_api
  name               = "${local.p}-${each.key}"
  handler            = each.value.handler
  filename           = data.archive_file.lambda.output_path
  source_code_hash   = data.archive_file.lambda.output_base64sha256
  timeout            = each.value.timeout
  environment        = merge(local.common_env, each.value.env)
  statements         = each.value.statements
  initiative         = each.value.initiative
  log_retention_days = var.log_retention_days
  layers             = var.adot_layer_arn == "" ? [] : [var.adot_layer_arn]
  tags               = { component = each.key }
}

locals {
  all_fn = merge(module.fn, module.fn_api)
}

# ---------------------------------------------------------------- Event source mappings
locals {
  sqs_consumers = {
    payments        = { queue = "confirmation", batch = 5, max = null }
    registration    = { queue = "result", batch = 5, max = null }
    callback        = { queue = "callback", batch = 5, max = null }
    projector       = { queue = "cqrs", batch = 10, max = null }
    trace           = { queue = "trace", batch = 10, max = null }
    lms-integration = { queue = "lms", batch = 5, max = null }
    gcp-publisher   = { queue = "gcp", batch = 5, max = null }
    # PAT06 Queue-Based Load Leveling: concurrencia máxima acotada sin reservar concurrencia
    registration-processor = { queue = "registration", batch = 1, max = var.registration_max_concurrency }
  }
}

resource "aws_lambda_event_source_mapping" "sqs" {
  for_each                = local.sqs_consumers
  event_source_arn        = module.queue[each.value.queue].arn
  function_name           = local.all_fn[each.key].arn
  batch_size              = each.value.batch
  function_response_types = ["ReportBatchItemFailures"]
  enabled                 = each.key == "gcp-publisher" ? local.gcp_ready : true
  dynamic "scaling_config" {
    for_each = each.value.max == null ? [] : [each.value.max]
    content {
      maximum_concurrency = scaling_config.value
    }
  }
}

resource "aws_lambda_event_source_mapping" "relay" {
  event_source_arn               = aws_dynamodb_table.txn.stream_arn
  function_name                  = module.fn["relay"].arn
  starting_position              = "LATEST"
  batch_size                     = 10
  maximum_retry_attempts         = 10
  bisect_batch_on_function_error = true
  function_response_types        = ["ReportBatchItemFailures"]
  filter_criteria {
    filter {
      pattern = jsonencode({ eventName = ["INSERT"], dynamodb = { NewImage = { entity = { S = ["OUTBOX"] } } } })
    }
  }
  destination_config {
    on_failure {
      destination_arn = aws_sqs_queue.relay_dlq.arn
    }
  }
}
