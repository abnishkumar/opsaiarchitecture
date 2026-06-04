terraform {
  required_version = ">= 1.6.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.60"
    }
  }
  backend "s3" {
    # Configured via -backend-config in scripts/bootstrap.sh
    # bucket         = "<tf-state-bucket>"
    # key            = "genai-ops-mvp/terraform.tfstate"
    # region         = "us-east-1"
    # dynamodb_table = "<tf-lock-table>"
    # encrypt        = true
  }
}

provider "aws" {
  alias  = "primary"
  region = var.region_primary
}

provider "aws" {
  alias  = "secondary"
  region = var.region_secondary
}
