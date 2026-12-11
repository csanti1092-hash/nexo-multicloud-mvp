# =============================================================================
# Stack GCP run · 5 Cloud Run Services + 2 Cloud Run Jobs (imagen común por digest),
# suscripciones push autenticadas con DLT y Cloud Scheduler (3 jobs).
# min_instances = 0, max limitado, sin allUsers (ingress autenticado por IAM).
# =============================================================================
terraform {
  required_version = ">= 1.10"
  required_providers {
    google = { source = "hashicorp/google", version = "~> 7.0" }
  }
  backend "s3" {}
}

provider "google" {
  project               = var.project_id
  region                = var.region
  billing_project       = var.project_id
  user_project_override = true
  default_labels        = { project = "nexo-global", environment = var.environment, cost_center = "utech", managed_by = "terraform", owner = "architecture-team" }
}

data "terraform_remote_state" "aws" {
  backend = "s3"
  config  = { bucket = var.state_bucket, key = "aws/terraform.tfstate", region = var.aws_region }
}

data "terraform_remote_state" "base" {
  backend = "s3"
  config  = { bucket = var.state_bucket, key = "gcp-base/terraform.tfstate", region = var.aws_region }
}

data "terraform_remote_state" "azure" {
  count   = var.azure_enabled ? 1 : 0
  backend = "s3"
  config  = { bucket = var.state_bucket, key = "azure/terraform.tfstate", region = var.aws_region }
}

locals {
  p         = var.name_prefix
  aws       = data.terraform_remote_state.aws.outputs
  base      = data.terraform_remote_state.base.outputs
  sa        = local.base.service_accounts
  image     = var.image # <region>-docker.pkg.dev/<proyecto>/<repo>/nexo-gcp@sha256:...
  azure_url = var.azure_enabled ? data.terraform_remote_state.azure[0].outputs.app_url : ""
  run_url   = { for s in keys(local.services) : s => "https://${local.p}-${s}-${local.base.project_number}.${var.region}.run.app" }

  common_env = {
    GCP_PROJECT_ID     = var.project_id
    ENVIRONMENT        = var.environment
    FIRESTORE_DATABASE = local.base.firestore_database
    OTEL_ENABLED       = "true"
  }
  services = {
    "api-e360" = { sa = "run-i02", initiative = "i02", env = { ALLOWED_CALLERS = local.sa["aws-integration"] } }
    "identity-quality" = { sa = "run-i02", initiative = "i02", env = {
    ALLOWED_CALLERS = local.sa["push"], RISK_URL = "https://${local.p}-risk-engine-${local.base.project_number}.${var.region}.run.app" } }
    "risk-engine" = { sa = "run-i02", initiative = "i02", env = {
    ALLOWED_CALLERS = join(",", [local.sa["run-i02"], local.sa["scheduler"], local.sa["aws-integration"]]) } }
    "api-evidence" = { sa = "run-i03", initiative = "i03", env = {
      ALLOWED_CALLERS = local.sa["aws-integration"], CUSTODY_BUCKET = local.base.custody_bucket,
    TEMP_BUCKET = local.base.temp_bucket, RUNTIME_SA = local.sa["run-i03"] } }
    "custody" = { sa = "run-i03", initiative = "i03", env = {
    ALLOWED_CALLERS = local.sa["push"], CUSTODY_BUCKET = local.base.custody_bucket, TEMP_BUCKET = local.base.temp_bucket } }
  }
  invokers = {
    "api-e360-integration"     = { svc = "api-e360", sa = "aws-integration" }
    "api-evidence-integration" = { svc = "api-evidence", sa = "aws-integration" }
    "risk-engine-integration"  = { svc = "risk-engine", sa = "aws-integration" }
    "risk-engine-scheduler"    = { svc = "risk-engine", sa = "scheduler" }
    "risk-engine-identity"     = { svc = "risk-engine", sa = "run-i02" }
    "identity-quality-push"    = { svc = "identity-quality", sa = "push" }
    "custody-push"             = { svc = "custody", sa = "push" }
  }
}

resource "google_cloud_run_v2_service" "svc" {
  for_each             = local.services
  name                 = "${local.p}-${each.key}"
  location             = var.region
  ingress              = "INGRESS_TRAFFIC_ALL" # alcanzable desde AWS/Pub/Sub, pero sólo con ID token IAM válido
  deletion_protection  = false
  invoker_iam_disabled = false
  labels               = { initiative = each.value.initiative, component = each.key }
  template {
    service_account                  = local.sa[each.value.sa]
    timeout                          = "60s"
    max_instance_request_concurrency = 20
    scaling {
      min_instance_count = 0
      max_instance_count = var.max_instances
    }
    containers {
      image = local.image
      resources {
        limits            = { cpu = "1", memory = "512Mi" }
        cpu_idle          = true
        startup_cpu_boost = true
      }
      dynamic "env" {
        for_each = merge(local.common_env, { SERVICE = each.key }, each.value.env)
        content {
          name  = env.key
          value = env.value
        }
      }
      startup_probe {
        http_get { path = "/healthz" }
        initial_delay_seconds = 0
        period_seconds        = 3
        failure_threshold     = 10
      }
    }
  }
}

resource "google_cloud_run_v2_service_iam_member" "invoker" {
  for_each = local.invokers
  name     = google_cloud_run_v2_service.svc[each.value.svc].name
  location = var.region
  role     = "roles/run.invoker"
  member   = "serviceAccount:${local.sa[each.value.sa]}"
}

# ---------------------------------------------------------------- Cloud Run Jobs (recursos distintos)
resource "google_cloud_run_v2_job" "job" {
  for_each            = { ingest = "i02", evidence = "i03" }
  name                = "${local.p}-job-${each.key}"
  location            = var.region
  deletion_protection = false
  labels              = { initiative = each.value }
  template {
    task_count  = 1
    parallelism = 1
    template {
      service_account = local.sa["jobs"]
      timeout         = "300s"
      max_retries     = 1
      containers {
        image   = local.image
        command = ["python", "-m", "nexo_gcp", each.key]
        resources { limits = { cpu = "1", memory = "512Mi" } }
        dynamic "env" {
          for_each = merge(local.common_env, {
            SERVICE                 = "job-${each.key}"
            TOPIC_E360              = local.base.topics["estudiante360"]
            TOPIC_EVIDENCE          = local.base.topics["evidencias"]
            TEMP_BUCKET             = local.base.temp_bucket
            AWS_MOCKS_BASE_URL      = local.aws.mocks_base_url
            AWS_MOCKS_ROLE_ARN      = local.base.aws_jobs_role_arn
            AWS_FEDERATION_AUDIENCE = local.base.aws_federation_audience
            AWS_REGION              = local.aws.region
            AZURE_APP_URL           = local.azure_url
            AZURE_INTEGRATION_KEY   = local.aws.azure_integration_api_key # demo: env var (ver ADR-007)
            TARGET_STUDENT          = "NX-001"
            TARGET_ASSESSMENT       = "ASMT-101"
          })
          content {
            name  = env.key
            value = env.value
          }
        }
      }
    }
  }
}

resource "google_cloud_run_v2_job_iam_member" "executor" {
  for_each = { for pair in setproduct(["ingest", "evidence"], ["aws-integration", "scheduler"]) : "${pair[0]}-${pair[1]}" => { job = pair[0], sa = pair[1] } }
  name     = google_cloud_run_v2_job.job[each.value.job].name
  location = var.region
  role     = "roles/run.jobsExecutorWithOverrides" # run.jobs.run + overrides (CORRELATION_ID)
  member   = "serviceAccount:${local.sa[each.value.sa]}"
}

# Lectura del estado de ejecuciones (dashboard/ensayo)
resource "google_cloud_run_v2_job_iam_member" "viewer" {
  for_each = google_cloud_run_v2_job.job
  name     = each.value.name
  location = var.region
  role     = "roles/run.viewer"
  member   = "serviceAccount:${local.sa["aws-integration"]}"
}

# ---------------------------------------------------------------- Suscripciones push autenticadas + DLT
locals {
  subscriptions = {
    estudiante360 = { svc = "identity-quality", path = "/push/e360", dlt = "estudiante360-dlt" }
    evidencias    = { svc = "custody", path = "/push/evidence", dlt = "evidencias-dlt" }
  }
}

resource "google_pubsub_subscription" "push" {
  for_each             = local.subscriptions
  name                 = "${local.p}-${each.key}-push"
  topic                = local.base.topics[each.key]
  ack_deadline_seconds = 60
  push_config {
    push_endpoint = "${google_cloud_run_v2_service.svc[each.value.svc].uri}${each.value.path}"
    oidc_token {
      service_account_email = local.sa["push"]
      audience              = google_cloud_run_v2_service.svc[each.value.svc].uri
    }
  }
  retry_policy {
    minimum_backoff = "2s"
    maximum_backoff = "60s"
  }
  dead_letter_policy {
    dead_letter_topic     = "projects/${var.project_id}/topics/${local.base.topics[each.value.dlt]}"
    max_delivery_attempts = 5
  }
  expiration_policy { ttl = "" } # no expira por inactividad
  labels = { initiative = each.key == "estudiante360" ? "i02" : "i03" }
}

# Suscripciones pull sobre los DLT para inspección y reproceso controlado
resource "google_pubsub_subscription" "dlt" {
  for_each                   = local.subscriptions
  name                       = "${local.p}-${each.value.dlt}-hold"
  topic                      = local.base.topics[each.value.dlt]
  message_retention_duration = "604800s"
  expiration_policy { ttl = "" }
}

resource "google_pubsub_subscription_iam_member" "dlt_ack" {
  for_each     = local.subscriptions
  subscription = google_pubsub_subscription.push[each.key].name
  role         = "roles/pubsub.subscriber"
  member       = "serviceAccount:${local.base.pubsub_service_agent}"
}

# ---------------------------------------------------------------- Cloud Scheduler (3 jobs)
resource "google_cloud_scheduler_job" "jobs" {
  for_each  = { ingest = var.ingest_schedule, evidence = var.evidence_schedule }
  name      = "${local.p}-schedule-${each.key}"
  region    = var.region
  schedule  = each.value
  time_zone = "America/Lima"
  paused    = var.scheduler_paused
  http_target {
    http_method = "POST"
    uri         = "https://run.googleapis.com/v2/projects/${var.project_id}/locations/${var.region}/jobs/${google_cloud_run_v2_job.job[each.key].name}:run"
    oauth_token { service_account_email = local.sa["scheduler"] }
  }
}

resource "google_cloud_scheduler_job" "risk" {
  name      = "${local.p}-schedule-risk"
  region    = var.region
  schedule  = var.risk_schedule
  time_zone = "America/Lima"
  paused    = var.scheduler_paused
  http_target {
    http_method = "POST"
    uri         = "${google_cloud_run_v2_service.svc["risk-engine"].uri}/evaluate-pending"
    body        = base64encode("{\"trigger\":\"scheduler\"}")
    headers     = { "Content-Type" = "application/json" }
    oidc_token {
      service_account_email = local.sa["scheduler"]
      audience              = google_cloud_run_v2_service.svc["risk-engine"].uri
    }
  }
}
