#!/usr/bin/env bash
# Build ONE image with Cloud Build and deploy it as two Cloud Run services:
#   signalhub-api    (public)   ROLE=api
#   signalhub-worker (private)  ROLE=worker  - only Pub/Sub push + Cloud Scheduler can invoke it
# Usage:  PROJECT_ID=my-project ./infra/deploy.sh      (MIN_INSTANCES=1 on demo day)
set -euo pipefail
source "$(dirname "$0")/settings.sh"
need_env_file
MIN_INSTANCES="${MIN_INSTANCES:-0}"

PROJECT_NUMBER=$(gcloud projects describe "$PROJECT_ID" --format='value(projectNumber)')
API_BASE_URL=$(get API_BASE_URL); WEB_BASE_URL=$(get WEB_BASE_URL)
case "$API_BASE_URL" in *localhost*|*127.0.0.1*) echo "   (ignoring local API_BASE_URL from .env)"; API_BASE_URL="";; esac
case "$WEB_BASE_URL" in *localhost*|*127.0.0.1*) echo "   (ignoring local WEB_BASE_URL from .env)"; WEB_BASE_URL="";; esac
API_BASE_URL=${API_BASE_URL:-"https://signalhub-api-$PROJECT_NUMBER.$REGION.run.app"}
WEB_BASE_URL=${WEB_BASE_URL:-"https://$PROJECT_ID.web.app"}
TAG=$(git -C "$ROOT" rev-parse --short HEAD 2>/dev/null || date +%s)
IMAGE="$REGION-docker.pkg.dev/$PROJECT_ID/signalhub/backend:$TAG-$(date +%s)"

echo "==> Building $IMAGE"
gcloud builds submit "$ROOT/backend" --tag "$IMAGE" --project "$PROJECT_ID" --quiet

ENV_YAML=$(mktemp)
trap 'rm -f "$ENV_YAML" "$ENV_YAML".*' EXIT
cat > "$ENV_YAML" <<EOF
GCP_PROJECT_ID: "$PROJECT_ID"
GCP_REGION: "$REGION"
KMS_KEY_NAME: "projects/$PROJECT_ID/locations/$REGION/keyRings/signalhub/cryptoKeys/tokens"
PUBSUB_TOPIC: "signal-events"
API_BASE_URL: "$API_BASE_URL"
WEB_BASE_URL: "$WEB_BASE_URL"
EOF
# Every other plain setting that has a value. Without one, the default in app/core/config.py applies.
for name in $(plain_settings); do
  value=$(get "$name")
  if [ -n "$value" ] && ! grep -q "^$name:" "$ENV_YAML"; then
    printf "%s: '%s'\n" "$name" "${value//\'/\'\'}" >> "$ENV_YAML"
  fi
done
echo "   plain settings: $(cut -d: -f1 "$ENV_YAML" | tr '\n' ' ')"

# Only mount secrets that already have a version (e.g. Teams bot secret may come later)
SECRETS=""
for s in $(secret_settings); do
  if has_value "$s"; then
    SECRETS="${SECRETS:+$SECRETS,}$s=$s:latest"
  else
    echo "   (secret $s has no value yet - skipped)"
  fi
done

deploy() {  # $1 service  $2 role  $3 SA  $4 auth flag  $5.. extra flags
  local svc=$1 role=$2 sa=$3 authflag=$4; shift 4
  local vars="$ENV_YAML.$role"
  { cat "$ENV_YAML"; echo "ROLE: \"$role\""; } > "$vars"
  gcloud run deploy "$svc" --image "$IMAGE" --region "$REGION" --project "$PROJECT_ID" \
    --service-account "$sa@$PROJECT_ID.iam.gserviceaccount.com" "$authflag" \
    --env-vars-file "$vars" ${SECRETS:+--set-secrets "$SECRETS"} --memory 512Mi --cpu 1 --quiet "$@"
}

echo "==> Deploying signalhub-api (public)"
deploy signalhub-api api signalhub-api --allow-unauthenticated \
  --cpu-boost --concurrency 80 --timeout 60 --min-instances "$MIN_INSTANCES" --max-instances 3

echo "==> Deploying signalhub-worker (private)"
deploy signalhub-worker worker signalhub-worker --no-allow-unauthenticated \
  --cpu-boost --concurrency 20 --timeout 300 --min-instances 0 --max-instances 3

WORKER_URL=$(gcloud run services describe signalhub-worker --region "$REGION" --project "$PROJECT_ID" --format='value(status.url)')
cat <<EOF

✅ Deployed
  API_URL    = $API_BASE_URL      (use this in Slack / Entra / Google / Teams bot settings)
  WORKER_URL = $WORKER_URL
  Health     : curl $API_BASE_URL/health
Next (first deploy only): PROJECT_ID=$PROJECT_ID ./infra/wire.sh
EOF
