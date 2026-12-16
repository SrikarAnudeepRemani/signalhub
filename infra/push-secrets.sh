#!/usr/bin/env bash
# Upload secret values from backend/.env to Secret Manager (adds a new version; empty values skipped).
# Usage:  PROJECT_ID=my-project ./infra/push-secrets.sh
set -euo pipefail
: "${PROJECT_ID:?Set PROJECT_ID}"
ROOT=$(cd "$(dirname "$0")/.." && pwd)
ENV_FILE="$ROOT/backend/.env"
[ -f "$ENV_FILE" ] || { echo "Missing $ENV_FILE (copy backend/.env.example)"; exit 1; }
get() { grep -E "^$1=" "$ENV_FILE" | tail -1 | cut -d= -f2- | sed -e 's/[[:space:]]*#.*$//' -e 's/^"//' -e 's/"$//'; }

has_version() { [ -n "$(gcloud secrets versions list "$1" --project "$PROJECT_ID" --limit=1 --format='value(name)' 2>/dev/null)" ]; }

for s in STATE_SIGNING_KEY SLACK_CLIENT_SECRET SLACK_SIGNING_SECRET MS_CLIENT_SECRET GOOGLE_OAUTH_CLIENT_SECRET TEAMS_BOT_CLIENT_SECRET; do
  val=$(get "$s" || true)
  if [ -z "$val" ] && [ "$s" = "STATE_SIGNING_KEY" ] && ! has_version "$s"; then
    val=$(openssl rand -base64 48 | tr -d '\n')
    echo "   generated a random STATE_SIGNING_KEY"
  fi
  if [ -z "$val" ]; then echo "-- skip $s (empty)"; continue; fi
  gcloud secrets describe "$s" --project "$PROJECT_ID" >/dev/null 2>&1 \
    || gcloud secrets create "$s" --project "$PROJECT_ID" --replication-policy=automatic >/dev/null
  if [ "$(gcloud secrets versions access latest --secret "$s" --project "$PROJECT_ID" 2>/dev/null || true)" = "$val" ]; then
    echo "== $s (unchanged)"; continue
  fi
  printf '%s' "$val" | gcloud secrets versions add "$s" --project "$PROJECT_ID" --data-file=- >/dev/null
  echo "✔ $s"
done
