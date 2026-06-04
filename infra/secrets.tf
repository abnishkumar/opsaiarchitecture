# All runtime secrets live here. ECS pulls them at task start via the
# task-execution role. Never bake secrets into the image.

resource "aws_secretsmanager_secret" "app" {
  provider = aws.primary
  name     = "${var.project}/app"
  tags     = { Project = var.project }
}

resource "aws_secretsmanager_secret_version" "app" {
  provider  = aws.primary
  secret_id = aws_secretsmanager_secret.app.id
  secret_string = jsonencode({
    GEMINI_API_KEY   = var.gemini_api_key
    PINECONE_API_KEY = var.pinecone_api_key
    PINECONE_INDEX   = var.pinecone_index
    APP_API_KEY      = var.app_api_key
    ADMIN_API_KEY    = var.admin_api_key
  })
}
