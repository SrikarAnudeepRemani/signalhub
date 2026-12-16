#!/usr/bin/env bash
# Upload secret values from backend/.env to Secret Manager (adds a new version; empty values skipped).
# Usage:  PROJECT_ID=my-project ./infra/push-secrets.sh
set -euo pipefail
source "$(dirname "$0")/settings.sh"
need_env_file

for s in $(secret_settings); do
  val=$(get "$s")
  if [ -z "$val" ] && [ "$s" = "STATE_SIGNING_KEY" ] && ! has_value "$s"; then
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
