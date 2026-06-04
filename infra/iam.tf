data "aws_iam_policy_document" "task_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ecs-tasks.amazonaws.com"]
    }
  }
}

# Execution role: pull image + read secrets + write logs
resource "aws_iam_role" "task_execution" {
  provider           = aws.primary
  name               = "${var.project}-task-execution"
  assume_role_policy = data.aws_iam_policy_document.task_assume.json
}

resource "aws_iam_role_policy_attachment" "exec_managed" {
  provider   = aws.primary
  role       = aws_iam_role.task_execution.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

resource "aws_iam_role_policy" "exec_secrets" {
  provider = aws.primary
  name     = "${var.project}-exec-secrets"
  role     = aws_iam_role.task_execution.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect = "Allow"
      Action = ["secretsmanager:GetSecretValue"]
      Resource = [
        aws_secretsmanager_secret.app.arn,
      ]
    }]
  })
}

# Task role: used by app code (least-privilege — empty for this MVP)
resource "aws_iam_role" "task" {
  provider           = aws.primary
  name               = "${var.project}-task"
  assume_role_policy = data.aws_iam_policy_document.task_assume.json
}
