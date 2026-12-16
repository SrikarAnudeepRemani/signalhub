#!/usr/bin/env bash
# Build the Teams app package (manifest.json + icons -> teams/build/signalhub-teams.zip).
# Values come from backend/.env (WEB_BASE_URL, API_BASE_URL, TEAMS_BOT_CLIENT_ID) or the environment.
# Usage:  ./teams/build.sh     then Teams -> Apps -> Manage your apps -> Upload an app -> Upload a custom app
set -euo pipefail
DIR=$(cd "$(dirname "$0")" && pwd)
ROOT=$(dirname "$DIR")
ENV_FILE="$ROOT/backend/.env"
get() { [ -f "$ENV_FILE" ] && grep -E "^$1=" "$ENV_FILE" | tail -1 | cut -d= -f2- | sed -e 's/[[:space:]]*#.*$//' -e 's/^"//' -e 's/"$//' || true; }

WEB_BASE_URL=${WEB_BASE_URL:-$(get WEB_BASE_URL)}
API_BASE_URL=${API_BASE_URL:-$(get API_BASE_URL)}
BOT_ID=${TEAMS_BOT_CLIENT_ID:-$(get TEAMS_BOT_CLIENT_ID)}
if [ -n "${PROJECT_ID:-}" ]; then  # same defaults as infra/deploy.sh
  PN=$(gcloud projects describe "$PROJECT_ID" --format='value(projectNumber)')
  [ -z "$API_BASE_URL" ] && API_BASE_URL="https://signalhub-api-$PN.${REGION:-us-central1}.run.app"
  [ -z "$WEB_BASE_URL" ] && WEB_BASE_URL="https://$PROJECT_ID.web.app"
fi
[ -n "$WEB_BASE_URL" ] && [ -n "$API_BASE_URL" ] || { echo "Run as: PROJECT_ID=<id> ./teams/build.sh"; exit 1; }
case "$WEB_BASE_URL$API_BASE_URL" in *localhost*|*127.0.0.1*)
  echo "Teams needs public HTTPS URLs, not localhost. Run as: PROJECT_ID=<id> ./teams/build.sh"; exit 1;; esac
WEB_HOST=$(echo "$WEB_BASE_URL" | sed -E 's#^https?://##; s#/.*$##')
API_HOST=$(echo "$API_BASE_URL" | sed -E 's#^https?://##; s#/.*$##')
APP_ID=$(cat "$DIR/app-id.txt")

mkdir -p "$DIR/build"
WEB_HOST="$WEB_HOST" API_HOST="$API_HOST" BOT_ID="$BOT_ID" APP_ID="$APP_ID" node -e '
const fs = require("fs");
const dir = process.argv[1];
let text = fs.readFileSync(dir + "/manifest.template.json", "utf8")
  .replaceAll("{{TEAMS_APP_ID}}", process.env.APP_ID)
  .replaceAll("{{WEB_HOST}}", process.env.WEB_HOST)
  .replaceAll("{{API_HOST}}", process.env.API_HOST)
  .replaceAll("{{BOT_ID}}", process.env.BOT_ID || "");
const m = JSON.parse(text);
if (!process.env.BOT_ID) {           // tab-only package until the bot is registered
  delete m.bots;
  m.staticTabs = m.staticTabs.filter(t => t.entityId !== "conversations");
  console.log("(no TEAMS_BOT_CLIENT_ID yet: building a tab-only package)");
}
fs.writeFileSync(dir + "/build/manifest.json", JSON.stringify(m, null, 2));
' "$DIR"
cp "$DIR/color.png" "$DIR/outline.png" "$DIR/build/"
rm -f "$DIR/build/signalhub-teams.zip"
(cd "$DIR/build" && zip -q signalhub-teams.zip manifest.json color.png outline.png)
echo "✅ $DIR/build/signalhub-teams.zip  (tab: https://$WEB_HOST/teams, bot: ${BOT_ID:-none})"
