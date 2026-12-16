# The server's settings, read by the other scripts here and in teams/ (not run by itself).
# The names come from backend/.env.example, so a new setting is added there and nowhere else. Names that end in
# _SECRET, and STATE_SIGNING_KEY, go to Secret Manager. All the others are plain settings of the two services.
: "${PROJECT_ID:?Set PROJECT_ID}"
REGION="${REGION:-us-central1}"
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
ENV_FILE="$ROOT/backend/.env"
SECRET_NAMES='_SECRET$|^STATE_SIGNING_KEY$'

setting_names() { grep -oE '^[A-Z][A-Z0-9_]*' "$ROOT/backend/.env.example"; }
secret_settings() { setting_names | grep -E "$SECRET_NAMES"; }
plain_settings() { setting_names | grep -vE "$SECRET_NAMES"; }

need_env_file() { [ -f "$ENV_FILE" ] || { echo "Missing $ENV_FILE (copy backend/.env.example)"; exit 1; }; }
# The value of one setting in backend/.env, without quotes or a comment behind it
get() { { grep -E "^$1=" "$ENV_FILE" || true; } | tail -1 | cut -d= -f2- | sed -E -e 's/[[:space:]]+#.*$//' -e 's/[[:space:]]+$//' -e 's/^"(.*)"$/\1/'; }
# Sets API_BASE_URL and WEB_BASE_URL: the ones in backend/.env, or else the addresses Google gives this project.
# Addresses of your own computer are ignored, because nobody else can reach them.
public_addresses() {
  API_BASE_URL=$(get API_BASE_URL); WEB_BASE_URL=$(get WEB_BASE_URL)
  case "$API_BASE_URL" in *localhost*|*127.0.0.1*) echo "   (ignoring local API_BASE_URL from .env)"; API_BASE_URL="";; esac
  case "$WEB_BASE_URL" in *localhost*|*127.0.0.1*) echo "   (ignoring local WEB_BASE_URL from .env)"; WEB_BASE_URL="";; esac
  if [ -z "$API_BASE_URL" ]; then
    local number; number=$(gcloud projects describe "$PROJECT_ID" --format='value(projectNumber)')
    API_BASE_URL="https://signalhub-api-$number.$REGION.run.app"
  fi
  WEB_BASE_URL=${WEB_BASE_URL:-"https://$PROJECT_ID.web.app"}
}
has_value() { [ -n "$(gcloud secrets versions list "$1" --project "$PROJECT_ID" --limit=1 --format='value(name)' 2>/dev/null)" ]; }
