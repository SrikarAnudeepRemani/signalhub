# Testing: local first, then the cloud

| Stage | Where the API runs | What you need | What you can test |
|---|---|---|---|
| **A. Offline** | Your Mac, in-memory | Nothing (no accounts) | All backend logic: the automated tests, an end-to-end check and MCP |
| **B. Local + real services** | Your Mac, with real Firebase | GCP/Firebase project (+ optional Microsoft/Google/iCloud credentials) | The real app UI in your browser, live status and feed, Outlook Mail/Calendar, Teams chats, Google Calendar, Apple Mail, Siri, MCP |
| **C. Cloud** | Cloud Run | Everything in [setup.md](setup.md) | All 8 signals with real push webhooks, iPhone app, Android APK, Teams tab and bot, Slack |

Why some signals can only be tested in the cloud:
- Slack, Microsoft Graph push, Google push and the Teams bot all need a **public HTTPS** URL to call.
- Locally, Graph and Google automatically fall back to polling every 60 s (the app shows a notice). That still exercises the same sync code.

---

## Stage A: offline, no accounts (about 5 min)
```bash
cd backend
uv sync
uv run pytest -q                                        # expect: all passed
LOCAL_MODE=1 ROLE=all uv run uvicorn app.main:app --port 8000
```
In a second terminal:
```bash
API=http://localhost:8000 ./scripts/smoke.sh             # expect: 0 failed
```
Optional: open `http://localhost:8000/docs` to see the API, and try the MCP endpoint (Glean's way in):
1. Create a personal API token:
   ```bash
   curl -s -X POST localhost:8000/v1/auth/register -H 'Content-Type: application/json' \
     -d '{"email":"me@example.com","password":"password123"}'          # note the uid
   curl -s -X POST localhost:8000/v1/tokens -H "Authorization: Bearer dev:<uid>" \
     -H 'Content-Type: application/json' -d '{}'                       # note the shp_pat_ token
   ```
2. Run `npx @modelcontextprotocol/inspector`.
3. Choose Streamable HTTP, URL `http://localhost:8000/mcp`, header `Authorization: Bearer <shp_pat_...>`.
4. Call `list_signals`.

## Stage B: local API + real Firebase + real providers
**One-time setup** (also needed for the cloud later):
1. GCP project: run `PROJECT_ID=<id> ./infra/bootstrap.sh`. See [setup.md §3](setup.md).
2. Firebase:
   - Enable **Email/Password** sign-in.
   - Add a **Web app** and put its config in `mobile/.env`.
   - Deploy the Firestore rules and indexes; the indexes take a few minutes to build:
     ```bash
     npx firebase-tools deploy --only firestore --project <id>
     ```
3. Let your Mac use your Google identity for Firestore, Firebase Auth and KMS:
   ```bash
   gcloud auth application-default login
   gcloud auth application-default set-quota-project <id>
   ```
4. Config files:
   - `cp backend/.env.example backend/.env` and set `GCP_PROJECT_ID`, plus any provider credentials you already have.
   - `cp backend/.env.local.example backend/.env.local`: local overrides. No Pub/Sub; the scheduler runs in-process.
   - `cp mobile/.env.local.example mobile/.env.local`: points the app at `http://localhost:8000`.
5. For local OAuth, add these **extra** redirect URIs (keep the Cloud Run ones too):
   - Entra app → Authentication → Web: `http://localhost:8000/oauth/callback/microsoft`
   - Google client → Authorized redirect URIs: `http://localhost:8000/oauth/callback/google`
   - Slack requires HTTPS redirects, so test Slack in Stage C.

**Run it** (two terminals):
```bash
# terminal 1: API (+ worker + local scheduler)
cd backend && uv run uvicorn app.main:app --port 8000
# terminal 2: the real app UI in your browser (the same code as the phone app and the Teams tab)
cd mobile && npx expo start --web            # opens http://localhost:8081
```

**Test checklist:**

| Signal | What to do | What you should see |
|---|---|---|
| Account | Register, then log in, at http://localhost:8081 | Status board with 8 signals |
| Siri | Signals → Apple Siri → Connect, copy the token. Then run the `curl` in [siri-shortcut.md](siri-shortcut.md) against `http://localhost:8000` (or a Mac Shortcut) | A voice note appears in the Feed instantly |
| Outlook Mail | Connect, sign in with your M365 user. Send yourself an email from the *colleague* | Email appears within about 60 s (notice: polling) |
| Outlook Calendar | Connect, then create an event | Appears within about 60 s |
| Teams chat | Connect, then have the *colleague* send you a Teams chat | Appears within about 60 s |
| Google Calendar | Connect, then create an event | Appears within about 60 s |
| Gmail | Connect, then send an email to it and one from it | Both appear within about 60 s |
| Apple Mail | Connect an iCloud or other mailbox with an app password. Send it an email | Appears within about 60 s |
| Disconnect | Disconnect any signal | Status flips live; new items stop |
| MCP | Settings → Create a key, then MCP Inspector at `http://localhost:8000/mcp` | Tools list your real items |

The smoke test also works in Stage B. Use `FIREBASE_API_KEY` = your Firebase web API key:
```bash
API=http://localhost:8000 FIREBASE_API_KEY=<web api key> ./scripts/smoke.sh
```

Before moving on to Stage C, delete `mobile/.env.local`. Signals connected locally stay in polling mode, so reconnect them from the deployed app to switch them to push.

## Stage C: cloud (the real thing)
Follow [setup.md §7–10](setup.md): `push-secrets.sh` → `deploy.sh` → `wire.sh` → website → Teams package → Android app. Then:
```bash
API=<cloud API url> ./scripts/smoke.sh       # expect 13 passed, 0 failed (reads the web key from mobile/.env)
```
Then walk through [demo-script.md](demo-script.md), which covers every signal, both phones, Teams and MCP.

## Troubleshooting
| Symptom | Fix |
|---|---|
| `register` fails with "quota project" / identitytoolkit errors locally | `gcloud auth application-default set-quota-project <id>` |
| App shows "Missing or insufficient permissions" | Deploy Firestore rules: `npx firebase-tools deploy --only firestore --project <id>` |
| Local log: `FailedPrecondition: The query requires an index` | Indexes are still building (wait a few minutes), or deploy them (same command) |
| Card notice "Push unavailable … polling every minute" locally | Expected: providers can't reach localhost |
| OAuth error `redirect_uri mismatch` | Add the exact redirect URI shown in the error to the provider console |
| Cloud: Slack "URL didn't respond with the challenge" | `SLACK_SIGNING_SECRET` missing: run `push-secrets.sh` + `deploy.sh` again |
| Cloud: no items from push signals | Run `./infra/wire.sh`, then `gcloud run services logs read signalhub-worker --region us-central1` |
