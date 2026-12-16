# SignalHub — conventions for AI-assisted development

SignalHub captures 8 signals (Slack, Teams, Outlook Mail, Apple Mail, Siri, Android, Google Calendar,
Outlook Calendar) in near real time into Firestore. Phase 1 surface is the Expo app; Phase 2 surfaces
are the Teams tab (Expo web build) + Teams bot and the MCP server used by Glean.

## Layout
- `backend/` Python 3.12 + FastAPI, managed by `uv`. One image, two Cloud Run services (`ROLE=api|worker`).
  - `app/core/` models, signal catalog, store (Firestore + in-memory), vault (KMS), bus (Pub/Sub), services
  - `app/connectors/` one class per signal; `registry.py` maps signal -> connector
  - `app/api/` REST routes, webhooks, OAuth callback, ingest, Teams bot, MCP server
  - `app/worker/` Pub/Sub push consumer + Cloud Scheduler jobs
- `mobile/` Expo SDK 58 (TypeScript, Expo Router in `src/app/`). Web build = Teams tab.
- `infra/` gcloud scripts (bootstrap, push-secrets, deploy, wire) + Firestore rules/indexes.
- `teams/` Teams manifest template + build script. `glean/` Glean setup + Indexing API publisher.

## Commands
- Backend tests: `cd backend && uv run pytest -q` · smoke: `API=http://localhost:8000 ./scripts/smoke.sh` · lint: `uv run ruff check app tests`
- Run API locally without GCP: `cd backend && LOCAL_MODE=1 ROLE=all uv run uvicorn app.main:app --port 8000`
- Mobile typecheck: `cd mobile && npx tsc --noEmit` · web build: `npx expo export -p web`
- Deploy: `PROJECT_ID=... ./infra/deploy.sh` (then `./infra/wire.sh` once)

## Rules
1. **Connectors** implement `app/connectors/base.py::Connector`. Push notifications are only a doorbell:
   they trigger `sync()` from a stored cursor. Never trust webhook payloads without verification.
2. **Idempotency**: item ids are `{signal}_{sha1(externalId)}`; re-delivery must never duplicate.
3. **Secrets**: per-user credentials only via `SecretVault` (KMS). Never log tokens. Never commit `.env`.
4. **Firestore** documents use camelCase (Pydantic `Model.to_doc()`); clients may only read their own data.
5. **Every connector change ships with a fixture-based test** (`backend/tests/`), using `respx` for HTTP.
6. **Expo SDK 58**: check versioned docs before using Expo APIs; use `npx expo install` for packages.
   Platform-specific code goes in `*.web.ts` / `*.android.tsx` files, not runtime branches, when it
   imports native-only or browser-only modules.
7. Keep surfaces thin: business logic lives in `app/core/services`, shared by REST, the bot and MCP.
