resource "aws_ecr_repository" "app" {
  provider             = aws.primary
  name                 = var.project
  image_tag_mutability = "MUTABLE"
  image_scanning_configuration { scan_on_push = true }
  tags = { Project = var.project }
}

resource "aws_ecr_lifecycle_policy" "app" {
  provider   = aws.primary
  repository = aws_ecr_repository.app.name
  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "keep last 10"
      selection = {
        tagStatus   = "any"
        countType   = "imageCountMoreThan"
        countNumber = 10
      }
      action = { type = "expire" }
    }]
  })
}

# Replication to secondary region
resource "aws_ecr_replication_configuration" "app" {
  provider = aws.primary
  replication_configuration {
    rule {
      destination {
        region      = var.region_secondary
        registry_id = data.aws_caller_identity.current.account_id
      }
    }
  }
}

data "aws_caller_identity" "current" {
  provider = aws.primary
}
