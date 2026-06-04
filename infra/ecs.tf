resource "aws_ecs_cluster" "primary" {
  provider = aws.primary
  name     = "${var.project}-primary"
  setting {
    name  = "containerInsights"
    value = "enabled"
  }
}

resource "aws_cloudwatch_log_group" "app" {
  provider          = aws.primary
  name              = "/ecs/${var.project}"
  retention_in_days = 14
}

locals {
  image_uri = "${aws_ecr_repository.app.repository_url}:${var.image_tag}"

  # Task env: everything non-secret.  Secrets come from Secrets Manager below.
  env_vars = [
    { name = "APP_ENV", value = "aws" },
    { name = "AWS_REGION_PRIMARY", value = var.region_primary },
    { name = "AWS_REGION_SECONDARY", value = var.region_secondary },
    { name = "APP_MAX_CONCURRENCY", value = "4" },
    { name = "APP_RATE_LIMIT_PER_MIN", value = "60" },
    { name = "GEMINI_LLM_MODEL", value = "gemini-flash-lite-latest" },
    { name = "GEMINI_EMBED_MODEL", value = "gemini-embedding-001" },
  ]

  secret_refs = [
    { name = "GEMINI_API_KEY", valueFrom = "${aws_secretsmanager_secret.app.arn}:GEMINI_API_KEY::" },
    { name = "PINECONE_API_KEY", valueFrom = "${aws_secretsmanager_secret.app.arn}:PINECONE_API_KEY::" },
    { name = "PINECONE_INDEX", valueFrom = "${aws_secretsmanager_secret.app.arn}:PINECONE_INDEX::" },
    { name = "APP_API_KEY", valueFrom = "${aws_secretsmanager_secret.app.arn}:APP_API_KEY::" },
    { name = "ADMIN_API_KEY", valueFrom = "${aws_secretsmanager_secret.app.arn}:ADMIN_API_KEY::" },
  ]
}

resource "aws_ecs_task_definition" "app" {
  provider                 = aws.primary
  family                   = var.project
  network_mode             = "awsvpc"
  requires_compatibilities = ["FARGATE"]
  cpu                      = var.cpu
  memory                   = var.memory
  execution_role_arn       = aws_iam_role.task_execution.arn
  task_role_arn            = aws_iam_role.task.arn

  container_definitions = jsonencode([{
    name         = "app"
    image        = local.image_uri
    essential    = true
    portMappings = [{ containerPort = 8000, protocol = "tcp" }]
    environment  = local.env_vars
    secrets      = local.secret_refs
    logConfiguration = {
      logDriver = "awslogs"
      options = {
        awslogs-group         = aws_cloudwatch_log_group.app.name
        awslogs-region        = var.region_primary
        awslogs-stream-prefix = "app"
      }
    }
    healthCheck = {
      command     = ["CMD-SHELL", "curl -fsS http://localhost:8000/healthz || exit 1"]
      interval    = 30
      timeout     = 5
      retries     = 3
      startPeriod = 10
    }
  }])
}

resource "aws_ecs_service" "app" {
  provider        = aws.primary
  name            = var.project
  cluster         = aws_ecs_cluster.primary.id
  task_definition = aws_ecs_task_definition.app.arn
  desired_count   = var.desired_count
  launch_type     = "FARGATE"

  network_configuration {
    subnets          = local.subnet_ids
    security_groups  = [aws_security_group.svc.id]
    assign_public_ip = true
  }

  load_balancer {
    target_group_arn = aws_lb_target_group.app.arn
    container_name   = "app"
    container_port   = 8000
  }

  # Rolling deploy with circuit breaker = automatic rollback on failed deploy
  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }

  deployment_minimum_healthy_percent = 50
  deployment_maximum_percent         = 200

  depends_on = [aws_lb_listener.http]
}
