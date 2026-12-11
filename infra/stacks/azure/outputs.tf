output "app_name" { value = azurerm_linux_web_app.payments.name }
output "app_url" { value = "https://${azurerm_linux_web_app.payments.default_hostname}" }
output "expected_url_in_aws" {
  description = "Debe coincidir con azure_payments_url del stack AWS (azure_app_name = app_name)."
  value       = local.aws.azure_payments_url
}
output "resource_group" { value = data.azurerm_resource_group.rg.name }
output "storage_account" { value = azurerm_storage_account.ledger.name }
output "app_insights" { value = var.enable_monitoring ? azurerm_application_insights.ai[0].name : "deshabilitado" }
output "budget" { value = length(azurerm_consumption_budget_resource_group.rg) > 0 ? "configurado (RG)" : "no configurado: sin correos o sin permiso" }
