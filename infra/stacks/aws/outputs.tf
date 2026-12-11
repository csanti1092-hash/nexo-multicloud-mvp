output "aws_account_id" { value = local.account_id }
output "region" { value = var.region }
output "portal_url" { value = "https://${aws_cloudfront_distribution.spa.domain_name}" }
output "cloudfront_distribution_id" { value = aws_cloudfront_distribution.spa.id }
output "spa_bucket" { value = aws_s3_bucket.spa.bucket }
output "api_base_url" { value = local.api_base }
output "api_id" { value = aws_api_gateway_rest_api.api.id }
output "webhook_url" { value = "${local.api_base}/v1/webhooks/payments" }
output "mocks_base_url" { value = local.api_base }
output "mocks_execute_api_arn" { value = local.mock_api }
output "auth_mode" { value = var.auth_mode }
output "jwt_issuer" { value = local.jwt_issuer }
output "jwt_audience" { value = local.jwt_audience }
output "jwks_url" { value = "${local.api_base}/idp/.well-known/jwks.json" }
output "state_machine_arn" { value = aws_sfn_state_machine.saga.arn }
output "event_bus" { value = aws_cloudwatch_event_bus.domain.name }
output "tables" { value = local.tables }
output "queues" { value = { for k, q in module.queue : k => { url = q.url, dlq = q.dlq_url } } }
output "payments_provider" { value = var.payments_provider }
output "azure_payments_url" { value = local.azure_payments_url }
output "gcp_expected" {
  description = "Convenciones que el stack gcp-base debe respetar (WIF, SA, Cloud Run)."
  value = { wif_audience = local.gcp_wif_audience, service_accounts = local.gcp_sa, run_urls = local.gcp_run_url,
  topic = var.gcp_topic_e360, ready = local.gcp_ready }
}

# Roles de ejecución Lambda que GCP autoriza en la condición del provider WIF
output "wif_lambda_roles" {
  value = {
    publisher     = module.fn["gcp-publisher"].role_name
    integration   = module.fn["gcp-integration"].role_name
    observability = module.fn["operations"].role_name
  }
}

output "demo_password_command" {
  description = "Recupera la contraseña de demo SIN imprimirla en outputs ni en el state del CI."
  value       = "aws secretsmanager get-secret-value --secret-id ${aws_secretsmanager_secret.idp.name} --query SecretString --output text | jq -r .demoPassword"
}

# --- Sensibles: consumidos por los stacks azure y gcp-run vía terraform_remote_state (state cifrado S3)
output "webhook_hmac_secret" {
  value     = random_password.webhook_hmac.result
  sensitive = true
}
output "azure_payments_api_key" {
  value     = random_password.azure_payments_key.result
  sensitive = true
}
output "azure_integration_api_key" {
  value     = random_password.azure_integration_key.result
  sensitive = true
}
