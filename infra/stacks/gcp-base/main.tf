# =============================================================================
# Stack GCP base · APIs, Artifact Registry, cuentas de servicio, WIF AWS->GCP,
# Pub/Sub, Firestore (base de datos NOMBRADA), Storage y federación GCP->AWS.
# Diseñado para un proyecto COMPARTIDO con permisos limitados: cada bloque que
# exige permisos elevados tiene un flag y una alternativa documentada
# (docs/03-matriz-viabilidad.md y docs/solicitud-permisos.md).
# =============================================================================
terraform {
  required_version = ">= 1.10"
  required_providers {
    google = { source = "hashicorp/google", version = "~> 7.0" }
    aws    = { source = "hashicorp/aws", version = "~> 6.0" }
  }
  backend "s3" {}
}

provider "google" {
  project               = var.project_id
  region                = var.region
  billing_project       = var.project_id
  user_project_override = true
  default_labels        = local.labels
}

provider "aws" {
  region = var.aws_region
  default_tags { tags = merge(local.labels, { initiative = "i02" }) }
}

data "terraform_remote_state" "aws" {
  backend = "s3"
  config  = { bucket = var.state_bucket, key = "aws/terraform.tfstate", region = var.aws_region }
}

data "google_project" "this" {}

locals {
  p      = var.name_prefix
  aws    = data.terraform_remote_state.aws.outputs
  labels = { project = "nexo-global", environment = var.environment, cost_center = "utech", managed_by = "terraform", owner = "architecture-team" }
  apis = ["run.googleapis.com", "pubsub.googleapis.com", "firestore.googleapis.com", "storage.googleapis.com",
    "iam.googleapis.com", "iamcredentials.googleapis.com", "sts.googleapis.com", "cloudscheduler.googleapis.com",
    "artifactregistry.googleapis.com", "logging.googleapis.com", "cloudtrace.googleapis.com",
  "monitoring.googleapis.com", "cloudresourcemanager.googleapis.com"]

  # 8 cuentas de servicio con responsabilidades separadas (sin claves JSON)
  service_accounts = {
    "run-i02"           = "Runtime Cloud Run I-02 (API E360, Identidad y Calidad, Motor de Riesgo)"
    "run-i03"           = "Runtime Cloud Run I-03 (API Evidencias, Validación y Custodia)"
    "jobs"              = "Runtime Cloud Run Jobs (Ingesta y Recolección)"
    "push"              = "Identidad OIDC de suscripciones push Pub/Sub"
    "scheduler"         = "Cloud Scheduler (invoca jobs y motor de riesgo)"
    "aws-publisher"     = "WIF: Lambda Publicador GCP -> Pub/Sub"
    "aws-integration"   = "WIF: Lambda Integración GCP -> Cloud Run (IAM) y jobs"
    "aws-observability" = "WIF: Consulta Trazabilidad -> Cloud Logging (sólo lectura)"
  }
  sa = { for k, v in google_service_account.sa : k => v.email }

  aws_role_arn = { for k, role in local.aws.wif_lambda_roles : k => "arn:aws:sts::${local.aws.aws_account_id}:assumed-role/${role}" }
  wif_pool     = var.create_wif ? google_iam_workload_identity_pool.aws[0].name : "projects/${data.google_project.this.number}/locations/global/workloadIdentityPools/${var.wif_pool_id}"
}

# ---------------------------------------------------------------- APIs (opcional: puede requerir serviceusage.admin)
resource "google_project_service" "api" {
  for_each                   = var.manage_apis ? toset(local.apis) : toset([])
  service                    = each.value
  disable_on_destroy         = false # proyecto compartido: nunca deshabilitar APIs de otros
  disable_dependent_services = false
}

# ---------------------------------------------------------------- Artifact Registry
resource "google_artifact_registry_repository" "images" {
  repository_id = "${local.p}-images"
  location      = var.region
  format        = "DOCKER"
  description   = "Imágenes del MVP Nexo (digest inmutable)"
  cleanup_policies {
    id     = "keep-last-5"
    action = "KEEP"
    most_recent_versions { keep_count = 5 }
  }
  labels     = { initiative = "shared" }
  depends_on = [google_project_service.api]
}

# ---------------------------------------------------------------- Cuentas de servicio
resource "google_service_account" "sa" {
  for_each     = local.service_accounts
  account_id   = "${var.sa_prefix}-${each.key}"
  display_name = "${local.p} ${each.key}"
  description  = each.value
  depends_on   = [google_project_service.api]
}

# ---------------------------------------------------------------- WIF AWS -> GCP (PAT15)
resource "google_iam_workload_identity_pool" "aws" {
  count                     = var.create_wif ? 1 : 0
  workload_identity_pool_id = var.wif_pool_id
  display_name              = "Nexo AWS (MVP)"
  description               = "Federación de roles Lambda del MVP; sin claves JSON"
  depends_on                = [google_project_service.api]
}

resource "google_iam_workload_identity_pool_provider" "aws" {
  count                              = var.create_wif ? 1 : 0
  workload_identity_pool_id          = google_iam_workload_identity_pool.aws[0].workload_identity_pool_id
  workload_identity_pool_provider_id = var.wif_provider_id
  display_name                       = "AWS ${local.aws.aws_account_id}"
  aws { account_id = local.aws.aws_account_id }
  attribute_mapping = {
    "google.subject"     = "assertion.arn"
    "attribute.aws_role" = "assertion.arn.contains('assumed-role') ? assertion.arn.extract('{account_arn}assumed-role/') + 'assumed-role/' + assertion.arn.extract('assumed-role/{role_name}/') : assertion.arn"
  }
  # Sólo los 3 roles exactos del MVP pueden federarse (no toda la cuenta)
  attribute_condition = "attribute.aws_role in [${join(", ", [for a in values(local.aws_role_arn) : "'${a}'"])}]"
}

resource "google_service_account_iam_member" "wif_user" {
  for_each           = { publisher = "aws-publisher", integration = "aws-integration", observability = "aws-observability" }
  service_account_id = google_service_account.sa[each.value].name
  role               = "roles/iam.workloadIdentityUser"
  member             = "principalSet://iam.googleapis.com/${local.wif_pool}/attribute.aws_role/${local.aws_role_arn[each.key]}"
}

# generateIdToken (audiencia Cloud Run) para la integración
resource "google_service_account_iam_member" "wif_oidc" {
  service_account_id = google_service_account.sa["aws-integration"].name
  role               = "roles/iam.serviceAccountOpenIdTokenCreator"
  member             = "principalSet://iam.googleapis.com/${local.wif_pool}/attribute.aws_role/${local.aws_role_arn["integration"]}"
}

# URL firmada V4 (signBlob) de la API de Evidencias sobre su propia SA
resource "google_service_account_iam_member" "evidence_self_sign" {
  count              = var.enable_signed_urls ? 1 : 0
  service_account_id = google_service_account.sa["run-i03"].name
  role               = "roles/iam.serviceAccountTokenCreator"
  member             = "serviceAccount:${google_service_account.sa["run-i03"].email}"
}

# ---------------------------------------------------------------- Pub/Sub (temas + DLT)
resource "google_pubsub_topic" "topic" {
  for_each                   = toset(["estudiante360", "evidencias", "estudiante360-dlt", "evidencias-dlt"])
  name                       = "${local.p}-${each.key}"
  message_retention_duration = "86400s"
  labels                     = { initiative = startswith(each.key, "estudiante") ? "i02" : "i03" }
  depends_on                 = [google_project_service.api]
}

resource "google_pubsub_topic_iam_member" "publisher" {
  for_each = {
    aws-e360  = { topic = "estudiante360", sa = "aws-publisher" }
    jobs-e360 = { topic = "estudiante360", sa = "jobs" }
    jobs-evid = { topic = "evidencias", sa = "jobs" }
  }
  topic  = google_pubsub_topic.topic[each.value.topic].name
  role   = "roles/pubsub.publisher"
  member = "serviceAccount:${local.sa[each.value.sa]}"
}

# Agente de servicio de Pub/Sub: reenvío a DLT
resource "google_pubsub_topic_iam_member" "dlt_forwarding" {
  for_each = toset(["estudiante360-dlt", "evidencias-dlt"])
  topic    = google_pubsub_topic.topic[each.value].name
  role     = "roles/pubsub.publisher"
  member   = "serviceAccount:service-${data.google_project.this.number}@gcp-sa-pubsub.iam.gserviceaccount.com"
}

# ---------------------------------------------------------------- Firestore (base nombrada en proyecto compartido)
resource "google_firestore_database" "db" {
  count                   = var.create_firestore_database ? 1 : 0
  name                    = "${local.p}-db"
  location_id             = var.firestore_location
  type                    = "FIRESTORE_NATIVE"
  deletion_policy         = "DELETE"
  delete_protection_state = "DELETE_PROTECTION_DISABLED"
  depends_on              = [google_project_service.api]
}

# ---------------------------------------------------------------- Cloud Storage (temporal + custodia)
resource "google_storage_bucket" "temp" {
  name                        = "${local.p}-evidence-temp-${var.unique_suffix}"
  location                    = upper(var.region)
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = true
  lifecycle_rule {
    condition { age = 1 }
    action { type = "Delete" }
  }
  labels = { initiative = "i03" }
}

resource "google_storage_bucket" "custody" {
  name                        = "${local.p}-evidence-custody-${var.unique_suffix}"
  location                    = upper(var.region)
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = true # destroy espera a que venza la retención de demo
  versioning { enabled = true }
  retention_policy {
    retention_period = var.custody_retention_seconds
    is_locked        = false # SIN bloqueo irreversible (SPEC §4 I-03 regla 3)
  }
  labels = { initiative = "i03" }
}

resource "google_storage_bucket_iam_member" "access" {
  for_each = {
    jobs-temp-create  = { bucket = google_storage_bucket.temp.name, role = "roles/storage.objectCreator", sa = "jobs" }
    jobs-temp-read    = { bucket = google_storage_bucket.temp.name, role = "roles/storage.objectViewer", sa = "jobs" }
    i03-temp-admin    = { bucket = google_storage_bucket.temp.name, role = "roles/storage.objectUser", sa = "run-i03" }
    i03-custody-read  = { bucket = google_storage_bucket.custody.name, role = "roles/storage.objectViewer", sa = "run-i03" }
    i03-custody-write = { bucket = google_storage_bucket.custody.name, role = "roles/storage.objectCreator", sa = "run-i03" }
  }
  bucket = each.value.bucket
  role   = each.value.role
  member = "serviceAccount:${local.sa[each.value.sa]}"
}

# ---------------------------------------------------------------- IAM a nivel de proyecto (flag)
# Requiere resourcemanager.projects.setIamPolicy. Si no se tiene: manage_project_iam=false
# y entregar el output `project_iam_bindings_for_admin` al administrador del proyecto.
locals {
  project_bindings = concat(
    [for sa in ["run-i02", "run-i03", "jobs"] : { role = "roles/datastore.user", sa = sa }],
    [for sa in ["run-i02", "run-i03", "jobs"] : { role = "roles/cloudtrace.agent", sa = sa }],
    [{ role = "roles/logging.viewer", sa = "aws-observability" }],
  )
}

resource "google_project_iam_member" "bindings" {
  for_each = var.manage_project_iam ? { for b in local.project_bindings : "${b.sa}-${b.role}" => b } : {}
  project  = var.project_id
  role     = each.value.role
  member   = "serviceAccount:${local.sa[each.value.sa]}"
}

# ---------------------------------------------------------------- Federación GCP -> AWS (Jobs -> /mock/*)
data "aws_iam_policy_document" "gcp_trust" {
  statement {
    actions = ["sts:AssumeRoleWithWebIdentity"]
    principals {
      type        = "Federated"
      identifiers = ["accounts.google.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "accounts.google.com:aud"
      values   = [google_service_account.sa["jobs"].unique_id]
    }
    condition {
      test     = "StringEquals"
      variable = "accounts.google.com:oaud"
      values   = [var.aws_federation_audience]
    }
    condition {
      test     = "StringEquals"
      variable = "accounts.google.com:sub"
      values   = [google_service_account.sa["jobs"].unique_id]
    }
  }
}

resource "aws_iam_role" "gcp_jobs" {
  name                 = "${local.p}-gcp-jobs-mocks-reader"
  assume_role_policy   = data.aws_iam_policy_document.gcp_trust.json
  max_session_duration = 3600
}

resource "aws_iam_role_policy" "gcp_jobs" {
  name = "read-mocks-only"
  role = aws_iam_role.gcp_jobs.id
  policy = jsonencode({ Version = "2012-10-17", Statement = [{
    Effect   = "Allow", Action = "execute-api:Invoke",
    Resource = replace(local.aws.mocks_execute_api_arn, "/*/*/mock/*", "/*/GET/mock/*")
  }] })
}
