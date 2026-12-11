# ---------------------------------------------------------------- API Gateway REST regional (PAT10)
# Definido como OpenAPI 3 (contrato = infraestructura). Rutas de usuario con Lambda
# Authorizer (JWT); webhook con HMAC en la aplicación; /mock/* con AWS_IAM (SigV4).
locals {
  routes = {
    "/v1/auth/login"                        = { post = ["idp", "none"] }
    "/v1/auth/accounts"                     = { get = ["idp", "none"] }
    "/idp/.well-known/jwks.json"            = { get = ["idp", "none"] }
    "/idp/.well-known/openid-configuration" = { get = ["idp", "none"] }
    "/v1/offer"                             = { get = ["offer", "jwt"] }
    "/v1/enrollments"                       = { get = ["enrollments", "jwt"], post = ["enrollments", "jwt"] }
    "/v1/enrollments/{id}"                  = { get = ["enrollments", "jwt"] }
    "/v1/enrollments/{id}/pay"              = { post = ["enrollments", "jwt"] }
    "/v1/me/schedule"                       = { get = ["enrollments", "jwt"] }
    "/v1/webhooks/payments"                 = { post = ["webhook", "none"] }
    "/v1/students/{id}"                     = { get = ["gcp-integration", "jwt"] }
    "/v1/students/{id}/interventions"       = { get = ["gcp-integration", "jwt"], post = ["gcp-integration", "jwt"] }
    "/v1/evidence"                          = { get = ["gcp-integration", "jwt"] }
    "/v1/evidence/{id}/verify"              = { post = ["gcp-integration", "jwt"] }
    "/v1/evidence/{id}/download"            = { get = ["gcp-integration", "jwt"] }
    "/v1/demo/jobs/{job}"                   = { post = ["gcp-integration", "jwt"] }
    "/v1/operations"                        = { get = ["operations", "jwt"] }
    "/v1/operations/summary"                = { get = ["operations", "jwt"] }
    "/v1/operations/{correlationId}"        = { get = ["operations", "jwt"] }
    "/v1/finops"                            = { get = ["operations", "jwt"] }
    "/v1/demo/scenarios"                    = { post = ["operations", "jwt"] }
    "/v1/demo/reset"                        = { post = ["operations", "jwt"] }
    "/v1/demo/state"                        = { get = ["operations", "jwt"] }
    "/v1/demo/outbox/replay"                = { post = ["operations", "jwt"] }
    "/mock/{proxy+}"                        = { x-amazon-apigateway-any-method = ["mocks", "iam"] }
  }

  integrated = toset(distinct(flatten([for p, ms in local.routes : [for m, cfg in ms : cfg[0]]])))

  openapi = {
    openapi = "3.0.1"
    info    = { title = "${local.p}-api", version = "5.0.0", description = "Universidad Nexo Global - MVP multinube (ver contracts/openapi.yaml)" }
    paths = { for path, methods in local.routes : path => merge(
      length(regexall("\\{", path)) == 0 ? {} : {
        parameters = [for name in regexall("\\{([a-zA-Z]+)\\+?\\}", path) : {
        name = name[0], in = "path", required = true, schema = { type = "string" } }]
      },
      { for m, cfg in methods : m => merge({
        responses = {}
        "x-amazon-apigateway-integration" = {
          type                = "aws_proxy"
          httpMethod          = "POST"
          uri                 = module.fn[cfg[0]].invoke_arn
          passthroughBehavior = "when_no_match"
          timeoutInMillis     = 29000
        }
      }, cfg[1] == "jwt" ? { security = [{ jwt = [] }] } : cfg[1] == "iam" ? { security = [{ sigv4 = [] }] } : {}) }
    ) }
    components = {
      securitySchemes = {
        jwt = {
          type                           = "apiKey"
          name                           = "Authorization"
          in                             = "header"
          "x-amazon-apigateway-authtype" = "custom"
          "x-amazon-apigateway-authorizer" = {
            type                         = "request"
            identitySource               = "method.request.header.Authorization"
            authorizerUri                = module.fn["authorizer"].invoke_arn
            authorizerResultTtlInSeconds = 0
          }
        }
        sigv4 = { type = "apiKey", name = "Authorization", in = "header", "x-amazon-apigateway-authtype" = "awsSigv4" }
      }
    }
    "x-amazon-apigateway-gateway-responses" = {
      UNAUTHORIZED = {
        statusCode        = 401
        responseTemplates = { "application/json" = "{\"code\":\"UNAUTHENTICATED\",\"message\":\"Token inválido o ausente\",\"correlationId\":\"$context.requestId\",\"retryable\":false}" }
      }
      ACCESS_DENIED = {
        statusCode        = 403
        responseTemplates = { "application/json" = "{\"code\":\"FORBIDDEN\",\"message\":\"Rol o permiso insuficiente\",\"correlationId\":\"$context.requestId\",\"retryable\":false}" }
      }
      THROTTLED = {
        statusCode        = 429
        responseTemplates = { "application/json" = "{\"code\":\"RATE_LIMITED\",\"message\":\"Demasiadas solicitudes\",\"correlationId\":\"$context.requestId\",\"retryable\":true}" }
      }
    }
  }
}

resource "aws_api_gateway_rest_api" "api" {
  name = "${local.p}-api"
  body = jsonencode(local.openapi)
  endpoint_configuration { types = ["REGIONAL"] }
  # MVP-ADR-01: API regional compartida (no private API/VPN). Mitigación: auth + throttling.
  tags = { initiative = "shared" }
}

resource "aws_api_gateway_deployment" "api" {
  rest_api_id = aws_api_gateway_rest_api.api.id
  triggers    = { redeploy = sha1(aws_api_gateway_rest_api.api.body) }
  lifecycle { create_before_destroy = true }
}

resource "aws_iam_role" "apigw_logs" {
  count = var.enable_api_access_logs ? 1 : 0
  name  = "${local.p}-apigw-cloudwatch"
  assume_role_policy = jsonencode({ Version = "2012-10-17", Statement = [{ Effect = "Allow",
  Principal = { Service = "apigateway.amazonaws.com" }, Action = "sts:AssumeRole" }] })
}

resource "aws_iam_role_policy_attachment" "apigw_logs" {
  count      = var.enable_api_access_logs ? 1 : 0
  role       = aws_iam_role.apigw_logs[0].name
  policy_arn = "arn:${data.aws_partition.current.partition}:iam::aws:policy/service-role/AmazonAPIGatewayPushToCloudWatchLogs"
}

# Ajuste a nivel de CUENTA (único por región). Si la cuenta ya lo tiene, deje enable_api_access_logs=false.
resource "aws_api_gateway_account" "this" {
  count               = var.enable_api_access_logs ? 1 : 0
  cloudwatch_role_arn = aws_iam_role.apigw_logs[0].arn
}

resource "aws_cloudwatch_log_group" "api_access" {
  name              = "/aws/apigateway/${local.p}-access"
  retention_in_days = var.log_retention_days
}

resource "aws_api_gateway_stage" "api" {
  rest_api_id          = aws_api_gateway_rest_api.api.id
  deployment_id        = aws_api_gateway_deployment.api.id
  stage_name           = var.environment
  xray_tracing_enabled = true
  dynamic "access_log_settings" {
    for_each = var.enable_api_access_logs ? [1] : []
    content {
      destination_arn = aws_cloudwatch_log_group.api_access.arn
      format = jsonencode({ requestId = "$context.requestId", ip = "$context.identity.sourceIp", method = "$context.httpMethod",
        resource = "$context.resourcePath", status = "$context.status", latencyMs = "$context.responseLatency",
      xrayTraceId = "$context.xrayTraceId", authError = "$context.authorizer.error" })
    }
  }
  depends_on = [aws_api_gateway_account.this]
}

resource "aws_api_gateway_method_settings" "all" {
  rest_api_id = aws_api_gateway_rest_api.api.id
  stage_name  = aws_api_gateway_stage.api.stage_name
  method_path = "*/*"
  settings {
    throttling_rate_limit  = var.api_throttle_rate
    throttling_burst_limit = var.api_throttle_burst
    metrics_enabled        = true
    logging_level          = var.enable_api_access_logs ? "ERROR" : "OFF"
    data_trace_enabled     = false # nunca registrar cuerpos (tokens, datos personales)
  }
}

resource "aws_lambda_permission" "apigw" {
  for_each      = local.integrated
  statement_id  = "AllowApiGateway"
  action        = "lambda:InvokeFunction"
  function_name = module.fn[each.key].name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_api_gateway_rest_api.api.execution_arn}/*/*"
}

resource "aws_lambda_permission" "authorizer" {
  statement_id  = "AllowApiGatewayAuthorizer"
  action        = "lambda:InvokeFunction"
  function_name = module.fn["authorizer"].name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_api_gateway_rest_api.api.execution_arn}/authorizers/*"
}
