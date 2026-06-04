# Root module — every resource is in its own file (vpc.tf, ecr.tf, ecs.tf,
# alb.tf, iam.tf, secrets.tf). This file only holds shared locals / tags.

locals {
  common_tags = {
    Project     = var.project
    ManagedBy   = "terraform"
    Environment = "classroom"
  }
}
