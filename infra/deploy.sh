#!/usr/bin/env bash
# Build ONE image with Cloud Build and deploy it as two Cloud Run services:
#   signalhub-api    (public)   ROLE=api
#   signalhub-worker (private)  ROLE=worker  - only Pub/Sub push + Cloud Scheduler can invoke it
# Usage:  PROJECT_ID=my-project ./infra/deploy.sh      (MIN_INSTANCES=1 on demo day)
set -euo pipefail
: "${PROJECT_ID:?Set PROJECT_ID}"
REGION="${REGION:-us-central1}"
MIN_INSTANCES="${MIN_INSTANCES:-0}"
ROOT=$(cd "$(dirname "$0")/.." && pwd)
ENV_FILE="$ROOT/backend/.env"
[ -f "$ENV_FILE" ] || { echo "Missing $ENV_FILE (copy backend/.env.example)"; exit 1; }
get() { grep -E "^$1=" "$ENV_FILE" | tail -1 | cut -d= -f2- | sed -e 's/[[:space:]]*#.*$//' -e 's/^"//' -e 's/"$//' || true; }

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

MS_TENANT=$(get MS_OAUTH_TENANT); MS_TENANT=${MS_TENANT:-common}
ENV_YAML=$(mktemp)
trap 'rm -f "$ENV_YAML" "$ENV_YAML".*' EXIT
cat > "$ENV_YAML" <<EOF
GCP_PROJECT_ID: "$PROJECT_ID"
GCP_REGION: "$REGION"
KMS_KEY_NAME: "projects/$PROJECT_ID/locations/$REGION/keyRings/signalhub/cryptoKeys/tokens"
PUBSUB_TOPIC: "signal-events"
API_BASE_URL: "$API_BASE_URL"
WEB_BASE_URL: "$WEB_BASE_URL"
SLACK_CLIENT_ID: "$(get SLACK_CLIENT_ID)"
MS_CLIENT_ID: "$(get MS_CLIENT_ID)"
MS_OAUTH_TENANT: "$MS_TENANT"
GOOGLE_OAUTH_CLIENT_ID: "$(get GOOGLE_OAUTH_CLIENT_ID)"
TEAMS_BOT_CLIENT_ID: "$(get TEAMS_BOT_CLIENT_ID)"
TEAMS_BOT_TENANT_ID: "$(get TEAMS_BOT_TENANT_ID)"
SIRI_SHORTCUT_URL: "$(get SIRI_SHORTCUT_URL)"
EOF

# Only mount secrets that already have a version (e.g. Teams bot secret may come later)
SECRETS=""
for s in STATE_SIGNING_KEY SLACK_CLIENT_SECRET SLACK_SIGNING_SECRET MS_CLIENT_SECRET GOOGLE_OAUTH_CLIENT_SECRET TEAMS_BOT_CLIENT_SECRET; do
  if [ -n "$(gcloud secrets versions list "$s" --project "$PROJECT_ID" --limit=1 --format='value(name)' 2>/dev/null)" ]; then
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
