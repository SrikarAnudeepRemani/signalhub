#!/usr/bin/env bash
# End-to-end smoke test against a running SignalHub API (local or Cloud Run). No phone needed.
#
#   Offline server (LOCAL_MODE=1): ./scripts/smoke.sh
#   Cloud Run:                     API=<url> ./scripts/smoke.sh      (Firebase web key read from mobile/.env)
#   Local server + real Firebase:  FIREBASE_API_KEY=<web api key> ./scripts/smoke.sh
#
# Flow: register a throwaway user -> sign in -> every signal listed -> connect Siri -> ingest a voice note
# -> read it back (feed, search, MCP) -> disconnect with purge -> device token revoked -> delete the account.
set -uo pipefail
API="${API:-http://localhost:8000}"; API="${API%/}"
EMAIL="${EMAIL:-smoke+$(date +%s)@example.com}"
PASSWORD="${PASSWORD:-smoke-test-123}"
TMP=$(mktemp -d); trap 'rm -rf "$TMP"' EXIT
case "$API" in
  http://localhost*|http://127.0.0.1*) ;;  # a LOCAL_MODE server accepts dev tokens
  *) ENV_FILE="$(dirname "$0")/../mobile/.env"
     : "${FIREBASE_API_KEY:=$(sed -n 's/^EXPO_PUBLIC_FIREBASE_API_KEY=//p' "$ENV_FILE" 2>/dev/null | tr -d "\"' ")}"
     # stop before creating an account that could not be deleted again
     [ -n "$FIREBASE_API_KEY" ] || { echo "Set FIREBASE_API_KEY, or fill in mobile/.env"; exit 1; } ;;
esac
pass=0; fail=0
ok() { echo "  ✅ $1"; pass=$((pass + 1)); }
ko() { echo "  ❌ $1"; fail=$((fail + 1)); }
# pick FIELD-EXPRESSION FILE   e.g. pick "d['uid']" "$TMP/r.json"
pick() { python3 -c "import sys,json; d=json.load(open(sys.argv[2])); print(eval(sys.argv[1]))" "$1" "$2" 2>/dev/null; }
call() {  # call METHOD PATH TOKEN [JSON] -> writes $TMP/r.json, echoes HTTP status
  local args=(-s -o "$TMP/r.json" -w '%{http_code}' -X "$1" "$API$2" -H 'Content-Type: application/json')
  [ -n "$3" ] && args+=(-H "Authorization: Bearer $3")
  [ -n "${4:-}" ] && args+=(-d "$4")
  curl "${args[@]}"
}

echo "SignalHub smoke test -> $API"
[ "$(call GET /health "")" = "200" ] && ok "API healthy" || { ko "API not reachable at $API"; exit 1; }

code=$(call POST /v1/auth/register "" "{\"email\":\"$EMAIL\",\"password\":\"$PASSWORD\",\"displayName\":\"Smoke Test\"}")
[ "$code" = "201" ] && ok "registered $EMAIL" || ko "register returned $code: $(cat "$TMP/r.json")"
UID_=$(pick "d['uid']" "$TMP/r.json")

if [ -n "${FIREBASE_API_KEY:-}" ]; then
  curl -s -o "$TMP/r.json" -X POST "https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword?key=$FIREBASE_API_KEY" \
    -H 'Content-Type: application/json' -d "{\"email\":\"$EMAIL\",\"password\":\"$PASSWORD\",\"returnSecureToken\":true}"
  USER_TOKEN=$(pick "d['idToken']" "$TMP/r.json")
  [ -n "$USER_TOKEN" ] && ok "signed in with Firebase" || { ko "Firebase sign-in failed: $(cat "$TMP/r.json")"; exit 1; }
else
  USER_TOKEN="dev:$UID_"  # only accepted by LOCAL_MODE servers
fi

call GET /v1/catalog "" >/dev/null
EXPECTED=$(pick "len(d['signals'])" "$TMP/r.json")
[ "$(call GET /v1/signals "$USER_TOKEN")" = "200" ] && [ -n "$EXPECTED" ] \
  && [ "$(pick "len(d['signals'])" "$TMP/r.json")" = "$EXPECTED" ] \
  && ok "status board lists all $EXPECTED signals of the catalog" || ko "signals: $(head -c 300 "$TMP/r.json")"

call POST /v1/connections/siri/connect "$USER_TOKEN" '{}' >/dev/null
DEV_TOKEN=$(pick "d['device']['token']" "$TMP/r.json")
[ -n "$DEV_TOKEN" ] && ok "Siri connected (device token issued)" || ko "connect siri: $(cat "$TMP/r.json")"

NOTE="Smoke test voice note $(date +%H:%M:%S)"
code=$(call POST /v1/ingest/device "$DEV_TOKEN" "{\"signal\":\"siri\",\"kind\":\"voice_note\",\"text\":\"$NOTE\",\"device\":\"smoke.sh\"}")
[ "$code" = "202" ] && ok "voice note ingested" || ko "ingest returned $code: $(cat "$TMP/r.json")"

found=""
for _ in 1 2 3 4 5 6 7 8 9 10; do  # Cloud Run + Pub/Sub processes asynchronously
  call GET "/v1/items?signal=siri&limit=5" "$USER_TOKEN" >/dev/null
  found=$(pick "[i for i in d['items'] if i['title']=='$NOTE'][0]['latencyMs']" "$TMP/r.json")
  [ -n "$found" ] && break; sleep 1
done
[ -n "$found" ] && ok "item visible in feed (capture latency ${found} ms)" || ko "item not found in feed"

call GET "/v1/items/search?q=smoke" "$USER_TOKEN" >/dev/null
[ "$(pick "d['items'][0]['id'].startswith('siri_')" "$TMP/r.json")" = "True" ] && ok "search finds it" || ko "search: $(head -c 300 "$TMP/r.json")"

call POST /v1/tokens "$USER_TOKEN" '{"label":"smoke"}' >/dev/null
PAT=$(pick "d['token']" "$TMP/r.json")
mcp() { curl -s -X POST "$API/mcp" -H "Authorization: Bearer $PAT" -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' -H 'MCP-Protocol-Version: 2025-06-18' -d "$1"; }
mcp '{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}' > "$TMP/r.json"
[ "$(pick "len(d['result']['tools'])" "$TMP/r.json")" -ge 6 ] 2>/dev/null && ok "MCP tools/list (Glean/Claude endpoint)" || ko "MCP tools/list failed"
mcp '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"search_items","arguments":{"query":"smoke"}}}' > "$TMP/r.json"
grep -q "Smoke test voice note" "$TMP/r.json" && ok "MCP search_items finds the note" || ko "MCP search_items: $(head -c 300 "$TMP/r.json")"

code=$(call DELETE "/v1/connections/siri?purge=true" "$USER_TOKEN")
[ "$code" = "200" ] && ok "Siri disconnected + data purged ($(pick "d['deletedItems']" "$TMP/r.json") items)" || ko "disconnect returned $code"
code=$(call POST /v1/ingest/device "$DEV_TOKEN" '{"signal":"siri","kind":"voice_note","text":"should fail"}')
[ "$code" = "401" ] && ok "device token revoked after disconnect" || ko "expected 401 after disconnect, got $code"

code=$(call DELETE /v1/me "$USER_TOKEN")
[ "$code" = "200" ] && ok "test account deleted" || ko "account delete returned $code"

echo "Result: $pass passed, $fail failed"
[ "$fail" -eq 0 ]
