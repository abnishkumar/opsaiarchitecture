#!/usr/bin/env bash
# Rollback = redeploy the previous task definition revision.
set -euo pipefail
source .env

REGION="${AWS_REGION_PRIMARY:-us-east-1}"
CLUSTER="${1:-genai-ops-mvp-primary}"
SERVICE="${2:-genai-ops-mvp}"

CURRENT=$(aws ecs describe-services --cluster "$CLUSTER" --services "$SERVICE" --region "$REGION" \
  --query 'services[0].taskDefinition' --output text)
FAMILY="${CURRENT%:*}"
CUR_REV="${CURRENT##*:}"
PREV_REV=$((CUR_REV - 1))

if [ "$PREV_REV" -lt 1 ]; then
  echo "!! no previous revision to roll back to"
  exit 1
fi

echo ">> rolling $SERVICE from rev $CUR_REV to rev $PREV_REV"
aws ecs update-service --cluster "$CLUSTER" --service "$SERVICE" \
  --task-definition "${FAMILY##*/}:${PREV_REV}" --region "$REGION" >/dev/null

aws ecs wait services-stable --cluster "$CLUSTER" --services "$SERVICE" --region "$REGION"
echo ">> rollback complete."
