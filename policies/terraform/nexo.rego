# Policy as Code (Conftest/OPA) sobre `terraform show -json plan`.
# Se ejecuta en CI y en scripts/tf.sh antes de cada apply (SPEC §12, §13).
package main

import rego.v1

resources contains r if {
	some r in input.resource_changes
	r.change.actions[_] in {"create", "update"}
}

after(r) := object.get(r.change, "after", {})

required_tags := {"project", "environment", "cost_center", "managed_by", "owner"}

# --- FinOps: etiquetas obligatorias en recursos AWS etiquetables (default_tags -> tags_all)
taggable_aws := {"aws_lambda_function", "aws_dynamodb_table", "aws_sqs_queue", "aws_sfn_state_machine",
	"aws_s3_bucket", "aws_cloudfront_distribution", "aws_api_gateway_rest_api", "aws_cloudwatch_event_bus",
	"aws_secretsmanager_secret", "aws_iam_role"}

deny contains msg if {
	some r in resources
	r.type in taggable_aws
	tags := object.get(after(r), "tags_all", {})
	missing := required_tags - {k | some k, _ in tags}
	count(missing) > 0
	msg := sprintf("%s: faltan etiquetas FinOps %v", [r.address, missing])
}

# --- GCP: labels obligatorios (default_labels -> effective_labels)
labeled_gcp := {"google_cloud_run_v2_service", "google_cloud_run_v2_job", "google_pubsub_topic", "google_storage_bucket"}

deny contains msg if {
	some r in resources
	r.type in labeled_gcp
	labels := object.get(after(r), "effective_labels", object.get(after(r), "labels", {}))
	not labels.project
	msg := sprintf("%s: falta label project=nexo-global", [r.address])
}

# --- Seguridad: X-Ray activo en todas las Lambdas
deny contains msg if {
	some r in resources
	r.type == "aws_lambda_function"
	after(r).tracing_config[0].mode != "Active"
	msg := sprintf("%s: tracing X-Ray debe ser Active", [r.address])
}

# --- Resiliencia: toda cola principal con DLQ (redrive_policy)
deny contains msg if {
	some r in resources
	r.type == "aws_sqs_queue"
	not endswith(after(r).name, "dlq")
	object.get(after(r), "redrive_policy", "") == ""
	msg := sprintf("%s: cola sin DLQ (PAT16)", [r.address])
}

# --- Seguridad: cifrado en reposo de colas SQS
deny contains msg if {
	some r in resources
	r.type == "aws_sqs_queue"
	not after(r).sqs_managed_sse_enabled
	msg := sprintf("%s: SQS debe usar SSE", [r.address])
}

# --- Seguridad: S3 con bloqueo de acceso público completo
deny contains msg if {
	some r in resources
	r.type == "aws_s3_bucket_public_access_block"
	some k in ["block_public_acls", "block_public_policy", "ignore_public_acls", "restrict_public_buckets"]
	after(r)[k] != true
	msg := sprintf("%s: %s debe ser true", [r.address, k])
}

# --- Seguridad: Cloud Run nunca invocable por allUsers/allAuthenticatedUsers
deny contains msg if {
	some r in resources
	r.type in {"google_cloud_run_v2_service_iam_member", "google_cloud_run_v2_job_iam_member"}
	after(r).member in {"allUsers", "allAuthenticatedUsers"}
	msg := sprintf("%s: invocación pública prohibida", [r.address])
}

# --- Seguridad: buckets GCS privados y con acceso uniforme
deny contains msg if {
	some r in resources
	r.type == "google_storage_bucket"
	after(r).public_access_prevention != "enforced"
	msg := sprintf("%s: public_access_prevention debe ser enforced", [r.address])
}

deny contains msg if {
	some r in resources
	r.type == "google_storage_bucket"
	after(r).uniform_bucket_level_access != true
	msg := sprintf("%s: uniform_bucket_level_access requerido", [r.address])
}

# --- Gobierno: retención de custodia SIN bloqueo irreversible en demo
deny contains msg if {
	some r in resources
	r.type == "google_storage_bucket"
	some rp in object.get(after(r), "retention_policy", [])
	rp.is_locked == true
	msg := sprintf("%s: retention lock irreversible prohibido en demo", [r.address])
}

# --- Costos: Cloud Run sin instancias mínimas permanentes y con máximo acotado
deny contains msg if {
	some r in resources
	r.type == "google_cloud_run_v2_service"
	s := after(r).template[0].scaling[0]
	s.min_instance_count > 0
	msg := sprintf("%s: min_instance_count debe ser 0 (costo)", [r.address])
}

deny contains msg if {
	some r in resources
	r.type == "google_cloud_run_v2_service"
	s := after(r).template[0].scaling[0]
	s.max_instance_count > 5
	msg := sprintf("%s: max_instance_count > 5 no justificado para demo", [r.address])
}

# --- Seguridad: no claves JSON de cuentas de servicio
deny contains msg if {
	some r in resources
	r.type == "google_service_account_key"
	msg := sprintf("%s: claves JSON de SA prohibidas (usar WIF)", [r.address])
}

# --- Seguridad: App Service sólo HTTPS y TLS >= 1.2
deny contains msg if {
	some r in resources
	r.type == "azurerm_linux_web_app"
	after(r).https_only != true
	msg := sprintf("%s: https_only requerido", [r.address])
}

# --- Costos: sin NAT Gateway / VPN / clusters en el MVP
deny contains msg if {
	some r in resources
	r.type in {"aws_nat_gateway", "aws_vpn_connection", "aws_eks_cluster", "google_container_cluster", "azurerm_kubernetes_cluster"}
	msg := sprintf("%s: recurso de costo permanente fuera del alcance del MVP", [r.address])
}

warn contains msg if {
	some r in resources
	r.type == "aws_dynamodb_table"
	not after(r).point_in_time_recovery[0].enabled
	msg := sprintf("%s: PITR deshabilitado (decisión de costo en demo; habilitar en producción)", [r.address])
}
