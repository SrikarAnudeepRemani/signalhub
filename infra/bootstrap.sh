#!/usr/bin/env bash
# One-time, idempotent GCP setup for SignalHub (safe to re-run).
# Usage:  PROJECT_ID=my-project ./infra/bootstrap.sh        (REGION defaults to us-central1)
set -euo pipefail
source "$(dirname "$0")/settings.sh"
gcloud config set project "$PROJECT_ID" >/dev/null
PROJECT_NUMBER=$(gcloud projects describe "$PROJECT_ID" --format='value(projectNumber)')
API_SA="signalhub-api@$PROJECT_ID.iam.gserviceaccount.com"
WORKER_SA="signalhub-worker@$PROJECT_ID.iam.gserviceaccount.com"
INVOKER_SA="signalhub-invoker@$PROJECT_ID.iam.gserviceaccount.com"
PUBSUB_AGENT="service-$PROJECT_NUMBER@gcp-sa-pubsub.iam.gserviceaccount.com"
q() { "$@" --quiet >/dev/null; }
# retry: Google-managed service agents can take ~1 min to appear in a brand-new project
retry() { local n=0; until "$@"; do n=$((n + 1)); [ "$n" -ge 6 ] && return 1; echo "   ...retrying in 15s"; sleep 15; done; }

echo "==> Enabling APIs (takes ~1 min)"
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com \
  pubsub.googleapis.com cloudscheduler.googleapis.com cloudkms.googleapis.com secretmanager.googleapis.com \
  firestore.googleapis.com iamcredentials.googleapis.com identitytoolkit.googleapis.com firebase.googleapis.com \
  firebasehosting.googleapis.com calendar-json.googleapis.com gmail.googleapis.com clouderrorreporting.googleapis.com

echo "==> Firestore (Native mode, $REGION - location is permanent)"
gcloud firestore databases describe --database='(default)' >/dev/null 2>&1 \
  || gcloud firestore databases create --location="$REGION" --type=firestore-native
gcloud firestore fields ttls update expireAt --collection-group=items --enable-ttl --quiet >/dev/null 2>&1 \
  || echo "   (TTL policy request submitted or already enabled)"

echo "==> Artifact Registry"
gcloud artifacts repositories describe signalhub --location="$REGION" >/dev/null 2>&1 \
  || gcloud artifacts repositories create signalhub --repository-format=docker --location="$REGION"

echo "==> Cloud KMS key for per-user token encryption"
gcloud kms keyrings describe signalhub --location="$REGION" >/dev/null 2>&1 \
  || gcloud kms keyrings create signalhub --location="$REGION"
gcloud kms keys describe tokens --keyring=signalhub --location="$REGION" >/dev/null 2>&1 \
  || gcloud kms keys create tokens --keyring=signalhub --location="$REGION" --purpose=encryption

echo "==> Pub/Sub topics"
for t in signal-events signal-events-dlq gmail-push; do
  gcloud pubsub topics describe "$t" >/dev/null 2>&1 || gcloud pubsub topics create "$t"
done
gcloud pubsub subscriptions describe signal-events-dlq-sub >/dev/null 2>&1 \
  || gcloud pubsub subscriptions create signal-events-dlq-sub --topic=signal-events-dlq

echo "==> Service accounts (no keys are ever created)"
mk_sa() { gcloud iam service-accounts describe "$1@$PROJECT_ID.iam.gserviceaccount.com" >/dev/null 2>&1 \
  || gcloud iam service-accounts create "$1" --display-name="$2"; }
mk_sa signalhub-api "SignalHub API (Cloud Run)"
mk_sa signalhub-worker "SignalHub worker (Cloud Run)"
mk_sa signalhub-invoker "SignalHub invoker (Pub/Sub push + Scheduler -> worker)"
sleep 5  # IAM propagation

echo "==> IAM (least privilege)"
proj_role() { q gcloud projects add-iam-policy-binding "$PROJECT_ID" --member="serviceAccount:$1" --role="$2" --condition=None; }
for SA in "$API_SA" "$WORKER_SA"; do
  proj_role "$SA" roles/datastore.user
  proj_role "$SA" roles/secretmanager.secretAccessor
  q gcloud kms keys add-iam-policy-binding tokens --keyring=signalhub --location="$REGION" \
    --member="serviceAccount:$SA" --role=roles/cloudkms.cryptoKeyEncrypterDecrypter
  q gcloud pubsub topics add-iam-policy-binding signal-events --member="serviceAccount:$SA" --role=roles/pubsub.publisher
done
proj_role "$API_SA" roles/firebaseauth.admin
# Gmail puts its notifications on this topic
q gcloud pubsub topics add-iam-policy-binding gmail-push \
  --member="serviceAccount:gmail-api-push@system.gserviceaccount.com" --role=roles/pubsub.publisher
# Pub/Sub service agent: publish to the dead-letter topic + mint OIDC tokens for authenticated push
retry q gcloud pubsub topics add-iam-policy-binding signal-events-dlq --member="serviceAccount:$PUBSUB_AGENT" --role=roles/pubsub.publisher
retry q gcloud iam service-accounts add-iam-policy-binding "$INVOKER_SA" --member="serviceAccount:$PUBSUB_AGENT" \
  --role=roles/iam.serviceAccountTokenCreator
# Cloud Build (gcloud builds submit) runs as the default compute SA in new projects
proj_role "$PROJECT_NUMBER-compute@developer.gserviceaccount.com" roles/cloudbuild.builds.builder || true

echo "==> Secret Manager placeholders (values are added by infra/push-secrets.sh)"
for s in $(secret_settings); do
  gcloud secrets describe "$s" >/dev/null 2>&1 || q gcloud secrets create "$s" --replication-policy=automatic
done

cat <<EOF

✅ Bootstrap complete for $PROJECT_ID ($REGION)
Next:
  1. cp backend/.env.example backend/.env  and fill it in (Appendix A10)
  2. PROJECT_ID=$PROJECT_ID ./infra/push-secrets.sh
  3. PROJECT_ID=$PROJECT_ID ./infra/deploy.sh
  4. PROJECT_ID=$PROJECT_ID ./infra/wire.sh
EOF
