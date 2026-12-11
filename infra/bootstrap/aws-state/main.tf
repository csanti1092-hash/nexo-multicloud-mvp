# =============================================================================
# Bootstrap (una vez, estado LOCAL): bucket S3 para el estado remoto de todos los
# stacks (versionado, cifrado, privado, TLS obligatorio, bloqueo nativo
# use_lockfile) y, opcionalmente, proveedor OIDC + rol para GitHub Actions.
# Se separa para no destruir el backend accidentalmente (SPEC §12).
# =============================================================================
terraform {
  required_version = ">= 1.10"
  required_providers {
    aws    = { source = "hashicorp/aws", version = "~> 6.0" }
    random = { source = "hashicorp/random", version = "~> 3.6" }
  }
}

variable "region" {
  type    = string
  default = "us-east-1"
}
variable "name_prefix" {
  type    = string
  default = "nexo-demo"
}
variable "github_repository" {
  description = "owner/repo para OIDC de GitHub Actions. Vacío = no crear (despliegue desde Codespaces)."
  type        = string
  default     = ""
}
variable "github_environment" {
  type    = string
  default = "demo"
}

provider "aws" {
  region = var.region
  default_tags {
    tags = { project = "nexo-global", environment = "demo", cost_center = "utech", managed_by = "terraform", owner = "architecture-team", initiative = "shared" }
  }
}

data "aws_caller_identity" "me" {}

resource "random_id" "suffix" {
  byte_length = 3
}

resource "aws_s3_bucket" "state" {
  bucket = "${var.name_prefix}-tfstate-${data.aws_caller_identity.me.account_id}-${random_id.suffix.hex}"
  lifecycle { prevent_destroy = true }
}

resource "aws_s3_bucket_versioning" "state" {
  bucket = aws_s3_bucket.state.id
  versioning_configuration { status = "Enabled" }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "state" {
  bucket = aws_s3_bucket.state.id
  rule {
    apply_server_side_encryption_by_default { sse_algorithm = "AES256" }
  }
}

resource "aws_s3_bucket_public_access_block" "state" {
  bucket                  = aws_s3_bucket.state.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_lifecycle_configuration" "state" {
  bucket = aws_s3_bucket.state.id
  rule {
    id     = "expire-old-versions"
    status = "Enabled"
    filter {}
    noncurrent_version_expiration { noncurrent_days = 30 }
  }
}

resource "aws_s3_bucket_policy" "state" {
  bucket = aws_s3_bucket.state.id
  policy = jsonencode({ Version = "2012-10-17", Statement = [{
    Sid       = "DenyInsecureTransport", Effect = "Deny", Principal = "*", Action = "s3:*",
    Resource  = [aws_s3_bucket.state.arn, "${aws_s3_bucket.state.arn}/*"],
    Condition = { Bool = { "aws:SecureTransport" = "false" } }
  }] })
  depends_on = [aws_s3_bucket_public_access_block.state]
}

# ---------------------------------------------------------------- GitHub Actions OIDC (opcional)
resource "aws_iam_openid_connect_provider" "github" {
  count          = var.github_repository == "" ? 0 : 1
  url            = "https://token.actions.githubusercontent.com"
  client_id_list = ["sts.amazonaws.com"]
}

resource "aws_iam_role" "github" {
  count = var.github_repository == "" ? 0 : 1
  name  = "${var.name_prefix}-github-deploy"
  assume_role_policy = jsonencode({ Version = "2012-10-17", Statement = [{
    Effect    = "Allow", Action = "sts:AssumeRoleWithWebIdentity",
    Principal = { Federated = aws_iam_openid_connect_provider.github[0].arn },
    Condition = {
      StringEquals = { "token.actions.githubusercontent.com:aud" = "sts.amazonaws.com",
      "token.actions.githubusercontent.com:sub" = "repo:${var.github_repository}:environment:${var.github_environment}" }
    }
  }] })
}

# Permisos acotados a los servicios del MVP; IAM limitado a recursos con el prefijo.
resource "aws_iam_role_policy" "github" {
  count = var.github_repository == "" ? 0 : 1
  name  = "nexo-deploy-scoped"
  role  = aws_iam_role.github[0].id
  policy = jsonencode({ Version = "2012-10-17", Statement = [
    { Sid = "MvpServices", Effect = "Allow", Resource = "*", Action = [
      "lambda:*", "apigateway:*", "states:*", "dynamodb:*", "sqs:*", "events:*", "cloudfront:*", "logs:*",
    "xray:*", "cloudwatch:*", "budgets:*", "sns:*", "secretsmanager:*", "tag:GetResources", "sts:GetCallerIdentity"] },
    { Sid = "S3Mvp", Effect = "Allow", Action = "s3:*", Resource = [
    "arn:aws:s3:::${var.name_prefix}-*", "arn:aws:s3:::${var.name_prefix}-*/*"] },
    { Sid = "IamPrefixed", Effect = "Allow", Action = ["iam:*Role*", "iam:PassRole", "iam:*RolePolicy*", "iam:TagRole", "iam:UntagRole"],
    Resource = "arn:aws:iam::${data.aws_caller_identity.me.account_id}:role/${var.name_prefix}-*" },
    { Sid = "IamOidcRead", Effect = "Allow", Action = ["iam:GetOpenIDConnectProvider", "iam:ListOpenIDConnectProviders"], Resource = "*" },
  ] })
}

output "state_bucket" { value = aws_s3_bucket.state.bucket }
output "region" { value = var.region }
output "unique_suffix" { value = random_id.suffix.hex }
output "github_role_arn" { value = var.github_repository == "" ? "" : aws_iam_role.github[0].arn }
output "backend_hcl" {
  value = "bucket       = \"${aws_s3_bucket.state.bucket}\"\nregion       = \"${var.region}\"\nencrypt      = true\nuse_lockfile = true\n"
}
