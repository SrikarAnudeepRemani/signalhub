# SignalHub: conventions for AI-assisted development

SignalHub captures signals (messages, email, calls, notes, calendar events) from many apps in near real time into
Firestore. People use it in the Expo app, in Microsoft Teams (the app's web build as a tab, plus a bot) and through
the MCP server for Glean and other assistants.

## Layout
- `backend/` Python 3.12 + FastAPI, managed by `uv`. One image, two Cloud Run services (`ROLE=api|worker`).
  - `app/connectors/` one file per signal. `registry.py` lists them, and everything else reads that list.
    Shared parts: `base.py` (contract, push or poll), `oauth.py` (sign-in), `http.py` (API client), `calendars.py`,
    `device.py`, `msgraph.py`
  - `app/core/` models, groups and setup types (`signals.py`), store, vault (KMS), bus (Pub/Sub), services
  - `app/api/` REST, sign-in callback, ingest, Teams bot, MCP server. Webhooks live in their connector
  - `app/worker/` Pub/Sub consumer + Cloud Scheduler jobs
- `mobile/` Expo SDK 58 (TypeScript, Expo Router in `src/app/`). The web build is also the Teams tab.
  - `src/lib/catalog.ts` the signals, groups and limits from `GET /v1/catalog`; `catalog.json` is the bundled copy
- `infra/` gcloud scripts, Firestore rules and indexes, website publishing, Android build.
- `teams/` Teams app package. `glean/` Glean setup + Indexing API publisher.

## Commands
- Backend: `cd backend && uv run pytest -q` and `uv run ruff check app tests`
- Run without Google Cloud: `cd backend && LOCAL_MODE=1 ROLE=all uv run uvicorn app.main:app --port 8000`
- Live check: `API=http://localhost:8000 ./scripts/smoke.sh`
- App: `cd mobile && npx tsc --noEmit`, web build `npx expo export -p web`
- After changing a signal, group or limit: `cd backend && uv run python -m app.core.services.catalog > ../mobile/src/lib/catalog.json`
- Deploy: `PROJECT_ID=... ./infra/deploy.sh`, then the website with `infra/deploy_web.py`. Server first.

## Rules
1. **One file per signal.** Shared code never names a signal; `tests/test_generic.py` enforces it. Texts, steps and
   limits for the screens come from the catalog. See `docs/adding-a-signal.md`.
2. **A push notification is only a doorbell**: verify it, then `sync()` from the stored cursor.
3. **Idempotency**: item ids are `{signal}_{sha1(externalId)}`; re-delivery must never duplicate.
4. **Secrets**: per-user credentials only via `SecretVault` (KMS). Never log tokens. Never commit `.env`.
   New settings go into `core/config.py` and `.env.example`; the deploy scripts read the names from there.
5. **Firestore** documents use camelCase (`Model.to_doc()`); clients may only read their own data.
6. **Every connector change ships with a test** that uses recorded provider answers (`respx`).
7. **Expo SDK 58**: check the versioned docs before using Expo APIs; use `npx expo install` for packages.
   Platform code goes in `*.web.ts` / `*.android.tsx` files when it imports native-only or browser-only modules.
8. **Thin surfaces**: business logic lives in `app/core/services`, shared by REST, the bot and MCP.
