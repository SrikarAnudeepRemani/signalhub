# SignalHub

**All your work and personal signals in one place, captured in near real time.**

SignalHub captures information from **8 signals** into one central database. You can view it in three places:
- the **SignalHub mobile app** (iOS, Android);
- **Microsoft Teams** (a personal tab and a bot);
- **Glean** and other AI assistants, through an MCP server.

| Category | Signals | How it is captured | Latency |
|---|---|---|---|
| Messaging | **Slack** | Events API (events delivered on behalf of users) | ~1–3 s |
| | **Microsoft Teams** | Microsoft Graph: chats polled every 60 s | ≤ 60 s |
| Email | **Outlook Mail** | Graph change notifications that trigger a delta sync | ~2–5 s |
| | **Apple Mail** | iCloud IMAP with an app-specific password, polled every 60 s | ≤ 60 s |
| Phone / Voice | **Apple Siri** | "Hey Siri, Capture to SignalHub": an Apple Shortcut sends a POST to the API | ~1–2 s |
| | **Google Android** | Companion app: a call-log observer plus on-device speech-to-text | ~1–3 s |
| Calendar | **Google Calendar** | `events.watch` push channel that triggers a `syncToken` sync | ~2–10 s |
| | **Outlook Calendar** | Graph change notifications that trigger a delta sync | ~2–5 s |

Every captured item stores `latencyMs = capturedAt − occurredAt`, and the app shows it on each item. This proves "near real time" with numbers.

---

## Architecture

```mermaid
flowchart LR
  subgraph S["8 signals"]
    SL[Slack]
    OM[Outlook Mail]
    OC[Outlook Calendar]
    GC[Google Calendar]
    TM[Teams chats]
    AM[Apple Mail · iCloud]
    SI[Siri Shortcut]
    AN[Android app]
  end
  subgraph G["Google Cloud · serverless"]
    API["Cloud Run · api (public)<br/>FastAPI: REST · webhooks · OAuth<br/>device ingest · Teams bot · MCP"]
    PS[("Pub/Sub<br/>signal-events + dead-letter")]
    WK["Cloud Run · worker (private)<br/>connectors → normalize → idempotent save"]
    SC["Cloud Scheduler<br/>poll 1 min · renew 15 min"]
    FS[("Firestore")]
    KMS["Cloud KMS"]
  end
  subgraph U["Access surfaces"]
    APP["Expo app<br/>iOS · Android"]
    TAB["Teams tab<br/>(same Expo code, web build)"]
    BOT[Teams bot]
    MCP["Glean · Claude · Copilot<br/>(MCP)"]
  end
  SL & OM & OC & GC -- webhooks --> API
  SI & AN -- POST /v1/ingest/device --> API
  API -- publish --> PS -- "push (OIDC)" --> WK
  SC -- OIDC --> WK
  WK -- "delta / poll / IMAP" --> TM & AM & OM & OC & GC
  WK --> FS
  WK -.decrypt.-> KMS
  FS -- live listeners --> APP & TAB
  APP & TAB -- REST --> API
  BOT -- /api/messages --> API
  MCP -- /mcp --> API
```

**The pattern: the webhook is a doorbell, the sync does the delivery.**
- A provider notification only *triggers* a sync from a saved position (Graph `deltaLink`, Google `syncToken`, IMAP UID or a timestamp).
- Push and scheduled polling share the same code. A missed webhook never loses data.
- Item IDs are derived from the source ID, so a repeated delivery never creates a duplicate.

More detail: [docs/architecture.md](docs/architecture.md) · [docs/database.md](docs/database.md) · [docs/decisions.md](docs/decisions.md)

## Phase 1: mobile app
- **Register and log in.** Firebase Auth, with registration capped at **100 users** through the API.
- **Signals board.** All 8 signals with live status, account, item count, last event, average latency, and connect, disconnect and sync-now buttons.
- **Live feed.** Every captured item, newest first, filtered by category, with a link back to the source.
- **Connecting:**
  - OAuth signals (Slack, Teams, Outlook ×2, Google Calendar) open a system browser sign-in.
  - Apple Mail uses a form for the iCloud app-specific password.
  - Siri gets a device token plus a Shortcut.
  - Android asks for permissions, then captures automatically.

## Phase 2: the same features inside Microsoft Teams and Glean
- **Teams personal tab.** It is the **same Expo code** built for web (`expo export -p web`) and hosted on Firebase Hosting. Only the platform layer changes: Teams sign-in pop-ups instead of an in-app browser. Teams users never need the mobile app.
- **Teams bot.** Built with the Teams SDK for Python and mounted in the same FastAPI app. Commands: `status`, `recent [signal]`, `search <words>`, `connect <signal>` (replies with a sign-in link) and `disconnect <signal>`. It also posts proactive "new item captured" cards.
- **Glean.** A **remote MCP server** at `/mcp` exposes `list_signals`, `get_signal_status`, `connect_signal`, `disconnect_signal`, `get_recent_items` and `search_items`. Glean admins add remote MCP servers as **Actions**. A Glean Indexing API publisher (`glean/index_items.py`) makes captured items searchable in Glean, each one visible only to its owner. The same MCP server also works in Claude, Microsoft Copilot Studio and ChatGPT.
  - Glean has no self-serve tenant, so the MCP server is demonstrated live in MCP Inspector and Claude Code. The exact Glean admin steps are in [glean/README.md](glean/README.md).

## Tech stack (and why)
| Layer | Choice | Why |
|---|---|---|
| Compute | Cloud Run: `api` + `worker` from **one image** | Scales to zero, gives HTTPS webhook endpoints out of the box, free tier, no servers to run |
| Events | Pub/Sub (+ dead-letter topic) | Webhooks are acknowledged in under 100 ms, with retries and a place for failed messages |
| Database | **Firestore** | About $0 at 100 users, live listeners for a real-time UI, per-user security rules, automatic expiry |
| Backend | Python 3.12 + FastAPI + Pydantic | Async; official SDKs exist for Teams (Teams SDK, GA), MCP, Slack and Google |
| App | Expo SDK 58 (React Native + TypeScript) | One codebase for iOS, Android **and** the web build that becomes the Teams tab |
| Security | Cloud KMS, Secret Manager, OIDC, Firebase Auth | Tokens are encrypted, the worker is private, deploys need no keys |

Each decision, with the alternatives considered: [docs/decisions.md](docs/decisions.md).
Estimated cost: **≈ $1–5 per month** for 100 users.

## Code reuse
- **Backend.** REST, webhooks, scheduled jobs, the Teams bot and the MCP server all call the **same `app/core/services`**, in one codebase and one image.
- **Frontend.** One Expo codebase serves iOS, Android and the Teams tab, with platform files (`*.web.ts`, `*.android.tsx`).
- **Connectors.** One `Connector` base class covers all 8 signals. The 3 Microsoft signals share one Graph client, one OAuth app, one webhook and one renewal job.
- **Phase 2 added no new capture code.** It is only the tab build, the bot adapter and the MCP adapter.

## Repository layout
```
backend/   FastAPI service (api + worker), connectors, tests         -> Cloud Run
mobile/    Expo app (iOS, Android, Web = Teams tab) + Android call-log native module
infra/     bootstrap.sh · push-secrets.sh · deploy.sh · wire.sh · Firestore rules & indexes
teams/     Teams app manifest template + build.sh (zip for upload)
glean/     Glean setup guide, datasource definition, Indexing API publisher
docs/      architecture, database, decisions (ADRs), AI-native development, demo script, setup
```

## Quick start
**Run locally, no cloud needed.** This uses an in-memory store and processes events in-process.
```bash
cd backend && uv sync && uv run pytest -q          # 26 tests, all green
LOCAL_MODE=1 ROLE=all uv run uvicorn app.main:app --port 8000
API=http://localhost:8000 ./scripts/smoke.sh       # end-to-end check: 11/11
```
**Local with the real app and real providers:** see [docs/local-testing.md](docs/local-testing.md). It runs the API on your Mac against real Firebase, and the app in your browser.
**Deploy to GCP.** The full runbook with every console step is in [docs/setup.md](docs/setup.md).
```bash
PROJECT_ID=my-proj ./infra/bootstrap.sh       # APIs, Firestore, KMS, Pub/Sub, service accounts, secrets
cp backend/.env.example backend/.env           # fill in the Slack / Microsoft / Google / Teams app values
PROJECT_ID=my-proj ./infra/push-secrets.sh    # secrets -> Secret Manager
PROJECT_ID=my-proj ./infra/deploy.sh          # Cloud Build -> Cloud Run (api + worker)
PROJECT_ID=my-proj ./infra/wire.sh            # Pub/Sub push + Cloud Scheduler -> worker
cd mobile && npx expo export -p web && cd .. && npx firebase-tools deploy --only firestore,hosting --project my-proj
./teams/build.sh                               # Teams app zip -> upload as a custom app
```
**Mobile app.** Fill in `mobile/.env`, then:
- run `npx expo start`, which opens the app in Expo Go on an iPhone;
- run `npx eas-cli build -p android --profile preview` to get the Android APK with the call-log module.

## Security and privacy
- **Scopes:** read-only, least privilege, consented per signal.
- **Credentials:** OAuth tokens and IMAP passwords are **encrypted with Cloud KMS** in a server-only collection.
- **Webhooks:** every one is verified (Slack HMAC with a replay window, Graph `clientState`, Google channel token).
- **Service-to-service:** the worker accepts only OIDC-authenticated Pub/Sub and Scheduler calls.
- **Firestore rules:** users can only read their own data.
- **Device and API tokens:** stored as SHA-256 hashes and revocable.
- **Data minimisation:** at most a 2 KB snippet per item, no attachments, a 30-day automatic expiry, and deleting an account purges everything.

## AI-native development
This project was planned, researched, built, tested and reviewed with AI tools. Claude Code drove the plan, the API checks, the implementation and the tests. Every change was reviewed by AI and then by a person. See [docs/ai-native-development.md](docs/ai-native-development.md).

## Known limitations
These are stated openly:
- **Apple** offers no API for Siri history, call logs or Apple Mail. Capture therefore uses Siri Shortcuts and IMAP.
- **Android** call-log access is restricted on the Play Store, so the MVP ships as a sideloaded APK.
- **Teams chats** are polled every 60 s. Push for all of a user's chats is not documented for delegated permissions.
- **Google OAuth** is in "Testing" mode: at most 100 test users, and refresh tokens expire after 7 days.

Next steps:
- Teams SSO, plus "OAuth User" sign-in for Glean.
- An IMAP IDLE worker for Apple Mail.
- A native Siri App Intent.
- Glean indexing pushed live from the worker.
- Keyless CD with Workload Identity Federation, and Terraform.
