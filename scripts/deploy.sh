#!/usr/bin/env bash
# End-to-end local deploy: terraform init/apply -> docker build/push -> ECS update.
set -euo pipefail
source .env

REGION="${AWS_REGION_PRIMARY:-us-east-1}"
PROJECT="genai-ops-mvp"
TAG="${1:-$(date +%Y%m%d%H%M%S)}"

pushd infra >/dev/null
terraform init -reconfigure \
  -backend-config="bucket=${TF_STATE_BUCKET}" \
  -backend-config="key=${PROJECT}/terraform.tfstate" \
  -backend-config="region=${REGION}" \
  -backend-config="dynamodb_table=${TF_STATE_LOCK_TABLE}" \
  -backend-config="encrypt=true"

terraform apply -auto-approve \
  -var="gemini_api_key=${GEMINI_API_KEY}" \
  -var="pinecone_api_key=${PINECONE_API_KEY}" \
  -var="pinecone_index=${PINECONE_INDEX}" \
  -var="app_api_key=${APP_API_KEY}" \
  -var="admin_api_key=${ADMIN_API_KEY}" \
  -var="region_primary=${AWS_REGION_PRIMARY}" \
  -var="region_secondary=${AWS_REGION_SECONDARY}" \
  -var="image_tag=${TAG}"

ECR_URL=$(terraform output -raw ecr_repo_url)
CLUSTER=$(terraform output -raw primary_cluster)
ALB_DNS=$(terraform output -raw alb_dns)
popd >/dev/null

echo ">> docker login to ECR"
aws ecr get-login-password --region "$REGION" | docker login --username AWS --password-stdin "${ECR_URL%/*}"

echo ">> docker build + push: $ECR_URL:$TAG"
docker build -t "$ECR_URL:$TAG" .
docker push "$ECR_URL:$TAG"

echo ">> forcing new ECS deployment"
aws ecs update-service --cluster "$CLUSTER" --service "$PROJECT" --force-new-deployment --region "$REGION" >/dev/null

echo ">> waiting for service to stabilise"
aws ecs wait services-stable --cluster "$CLUSTER" --services "$PROJECT" --region "$REGION"

echo ">> deployed."
echo ">> app URL: http://${ALB_DNS}"
echo ">> smoke test:"
curl -fsS "http://${ALB_DNS}/healthz" && echo
