#!/usr/bin/env bash
# Wire Pub/Sub push + Cloud Scheduler to the private worker (run after the first deploy; idempotent).
# Usage:  PROJECT_ID=my-project ./infra/wire.sh
set -euo pipefail
source "$(dirname "$0")/settings.sh"
public_addresses
PROJECT_NUMBER=$(gcloud projects describe "$PROJECT_ID" --format='value(projectNumber)')
INVOKER_SA="signalhub-invoker@$PROJECT_ID.iam.gserviceaccount.com"
PUBSUB_AGENT="service-$PROJECT_NUMBER@gcp-sa-pubsub.iam.gserviceaccount.com"
WORKER_URL=$(gcloud run services describe signalhub-worker --region "$REGION" --project "$PROJECT_ID" --format='value(status.url)')
[ -n "$WORKER_URL" ] || { echo "Deploy first (infra/deploy.sh)"; exit 1; }

echo "==> Only the invoker SA may call the worker"
gcloud run services add-iam-policy-binding signalhub-worker --region "$REGION" --project "$PROJECT_ID" \
  --member="serviceAccount:$INVOKER_SA" --role=roles/run.invoker --quiet >/dev/null

echo "==> Pub/Sub push subscription -> $WORKER_URL/pubsub/signal-events"
PUSH_ARGS=(--push-endpoint="$WORKER_URL/pubsub/signal-events" --push-auth-service-account="$INVOKER_SA"
           --push-auth-token-audience="$WORKER_URL" --ack-deadline=120 --dead-letter-topic=signal-events-dlq
           --max-delivery-attempts=5 --min-retry-delay=5s --max-retry-delay=120s)
if gcloud pubsub subscriptions describe signal-events-push --project "$PROJECT_ID" >/dev/null 2>&1; then
  gcloud pubsub subscriptions update signal-events-push --project "$PROJECT_ID" "${PUSH_ARGS[@]}" >/dev/null
else
  gcloud pubsub subscriptions create signal-events-push --topic=signal-events --project "$PROJECT_ID" "${PUSH_ARGS[@]}" >/dev/null
fi
gcloud pubsub subscriptions add-iam-policy-binding signal-events-push --project "$PROJECT_ID" \
  --member="serviceAccount:$PUBSUB_AGENT" --role=roles/pubsub.subscriber --quiet >/dev/null

GMAIL_HOOK="$API_BASE_URL/webhooks/gmail"
echo "==> Gmail notifications -> $GMAIL_HOOK"
GMAIL_ARGS=(--push-endpoint="$GMAIL_HOOK" --push-auth-service-account="$INVOKER_SA" --push-auth-token-audience="$GMAIL_HOOK"
            --ack-deadline=30 --message-retention-duration=1h --min-retry-delay=5s --max-retry-delay=120s)
if gcloud pubsub subscriptions describe gmail-push-sub --project "$PROJECT_ID" >/dev/null 2>&1; then
  gcloud pubsub subscriptions update gmail-push-sub --project "$PROJECT_ID" "${GMAIL_ARGS[@]}" >/dev/null
else
  gcloud pubsub subscriptions create gmail-push-sub --topic=gmail-push --project "$PROJECT_ID" \
    --expiration-period=never "${GMAIL_ARGS[@]}" >/dev/null
fi

echo "==> Cloud Scheduler jobs (OIDC-authenticated)"
job() {  # name schedule path
  local args=(--location="$REGION" --project "$PROJECT_ID" --schedule="$2" --uri="$WORKER_URL$3" --http-method=POST
              --oidc-service-account-email="$INVOKER_SA" --oidc-token-audience="$WORKER_URL" --attempt-deadline=120s)
  if gcloud scheduler jobs describe "$1" --location="$REGION" --project "$PROJECT_ID" >/dev/null 2>&1; then
    gcloud scheduler jobs update http "$1" "${args[@]}" >/dev/null
  else
    gcloud scheduler jobs create http "$1" "${args[@]}" >/dev/null
  fi
  echo "   ✔ $1 ($2) -> $3"
}
job signalhub-poll "* * * * *" /jobs/poll
job signalhub-renew "*/15 * * * *" /jobs/renew

echo "✅ Wired. Watch logs: gcloud run services logs tail signalhub-worker --region $REGION"
