# The server's settings, read by the other scripts in this folder (not run by itself).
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
has_value() { [ -n "$(gcloud secrets versions list "$1" --project "$PROJECT_ID" --limit=1 --format='value(name)' 2>/dev/null)" ]; }
