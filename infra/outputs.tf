output "alb_dns" {
  value       = aws_lb.app.dns_name
  description = "Public URL of the primary-region app"
}

output "ecr_repo_url" {
  value = aws_ecr_repository.app.repository_url
}

output "primary_cluster" {
  value = aws_ecs_cluster.primary.name
}

output "secret_arn" {
  value     = aws_secretsmanager_secret.app.arn
  sensitive = true
}
