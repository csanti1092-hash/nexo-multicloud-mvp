output "service_urls" { value = { for k, s in google_cloud_run_v2_service.svc : k => s.uri } }
output "expected_urls" {
  description = "URL deterministas usadas por el stack AWS; deben coincidir con service_urls."
  value       = local.run_url
}
output "jobs" { value = { for k, j in google_cloud_run_v2_job.job : k => j.name } }
output "subscriptions" { value = { for k, s in google_pubsub_subscription.push : k => s.name } }
output "image" { value = var.image }
