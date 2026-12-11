output "project_id" { value = var.project_id }
output "project_number" { value = data.google_project.this.number }
output "region" { value = var.region }
output "artifact_registry" { value = "${var.region}-docker.pkg.dev/${var.project_id}/${google_artifact_registry_repository.images.repository_id}" }
output "service_accounts" { value = local.sa }
output "topics" { value = { for k, t in google_pubsub_topic.topic : k => t.name } }
output "firestore_database" { value = var.create_firestore_database ? google_firestore_database.db[0].name : "(default)" }
output "temp_bucket" { value = google_storage_bucket.temp.name }
output "custody_bucket" { value = google_storage_bucket.custody.name }
output "wif_audience" { value = "//iam.googleapis.com/${local.wif_pool}/providers/${var.wif_provider_id}" }
output "aws_jobs_role_arn" { value = aws_iam_role.gcp_jobs.arn }
output "aws_federation_audience" { value = var.aws_federation_audience }
output "pubsub_service_agent" { value = "service-${data.google_project.this.number}@gcp-sa-pubsub.iam.gserviceaccount.com" }

output "project_iam_bindings_for_admin" {
  description = "Si manage_project_iam=false, el administrador del proyecto debe aplicar estos bindings."
  value = [for b in local.project_bindings :
  "gcloud projects add-iam-policy-binding ${var.project_id} --member=serviceAccount:${local.sa[b.sa]} --role=${b.role} --condition=None"]
}
