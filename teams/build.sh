#!/usr/bin/env bash
# Build the Teams app package (manifest.json + icons -> teams/build/signalhub-teams.zip).
# The addresses and the bot id come from backend/.env, the names of the signals from the app's signal list.
# Usage:  PROJECT_ID=my-project ./teams/build.sh
#         then Teams -> Apps -> Manage your apps -> Upload an app -> Upload a custom app
set -euo pipefail
DIR=$(cd "$(dirname "$0")" && pwd)
source "$DIR/../infra/settings.sh"
need_env_file
public_addresses
BOT_ID=$(get TEAMS_BOT_CLIENT_ID)
# Every installation is its own Teams app, so its id is made here once and not kept in git
[ -s "$DIR/app-id.txt" ] || uuidgen | tr '[:upper:]' '[:lower:]' > "$DIR/app-id.txt"

mkdir -p "$DIR/build"
APP_ID=$(cat "$DIR/app-id.txt") BOT_ID="$BOT_ID" WEB_BASE_URL="$WEB_BASE_URL" API_BASE_URL="$API_BASE_URL" node -e '
const fs = require("fs");
const [dir, root] = process.argv.slice(1);
const names = JSON.parse(fs.readFileSync(root + "/mobile/src/lib/catalog.json", "utf8")).signals.map(s => s.name);
const values = {
  TEAMS_APP_ID: process.env.APP_ID,
  BOT_ID: process.env.BOT_ID,
  WEB_HOST: new URL(process.env.WEB_BASE_URL).host,
  API_HOST: new URL(process.env.API_BASE_URL).host,
  SIGNALS: new Intl.ListFormat("en-GB").format(names),
};
const text = fs.readFileSync(dir + "/manifest.template.json", "utf8").replace(/{{(\w+)}}/g, (_, name) => values[name]);
const m = JSON.parse(text);
if (!values.BOT_ID) {           // tab-only package until the bot is registered
  delete m.bots;
  m.staticTabs = m.staticTabs.filter(t => t.entityId !== "conversations");
  console.log("(no TEAMS_BOT_CLIENT_ID yet: building a tab-only package)");
}
fs.writeFileSync(dir + "/build/manifest.json", JSON.stringify(m, null, 2));
' "$DIR" "$ROOT"
cp "$DIR/color.png" "$DIR/outline.png" "$DIR/build/"
rm -f "$DIR/build/signalhub-teams.zip"
(cd "$DIR/build" && zip -q signalhub-teams.zip manifest.json color.png outline.png)
echo "✅ $DIR/build/signalhub-teams.zip  (tab: $WEB_BASE_URL/teams, bot: ${BOT_ID:-none})"
