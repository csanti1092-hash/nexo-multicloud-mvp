terraform {
  required_version = ">= 1.10" # backend S3 con use_lockfile (bloqueo nativo, sin DynamoDB)
  required_providers {
    aws     = { source = "hashicorp/aws", version = "~> 6.0" }
    archive = { source = "hashicorp/archive", version = "~> 2.7" }
    random  = { source = "hashicorp/random", version = "~> 3.6" }
    tls     = { source = "hashicorp/tls", version = "~> 4.0" }
  }
  # Configuración parcial: scripts/tf.sh aporta bucket/region/key (infra/environments/demo/backend.hcl)
  backend "s3" {}
}

provider "aws" {
  region = var.region
  default_tags {
    tags = local.tags
  }
}
