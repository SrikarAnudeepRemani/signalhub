# Architecture decisions (ADR-lite)

Each entry gives the decision, why it was chosen, the alternatives considered, and its consequences.

## ADR-001 · Serverless GCP: Cloud Run (`api` + `worker` from one image)
- **Decision:**
  - One Python container, deployed twice.
  - `signalhub-api` is public and receives webhooks, REST, OAuth, ingest, the Teams bot and MCP.
  - `signalhub-worker` is private and is only invokable by Pub/Sub and Scheduler through OIDC.
- **Why:**
  - It scales to zero and fits in the free tier at 100 users.
  - It gives HTTPS endpoints out of the box, which webhooks require.
  - There is no cluster or VM to manage.
  - Two services let us lock down the worker and scale each part independently, without a second codebase.
- **Alternatives:**
  - Cloud Functions: same platform, but many deploy units.
  - GKE: costs about $70+ per month and needs ops work.
  - App Engine: legacy.
  - A Compute Engine VM: patching and uptime become our job.
- **Consequences:**
  - Python cold starts take about 2 s. We mitigate them with Pub/Sub, so webhooks reply fast, plus startup CPU boost and `min-instances=1` on demo day.

## ADR-002 · Firestore as the central store
- **Decision:**
  - Firestore in Native mode, with per-user subcollections for connections and items.
  - Server-only collections hold secrets and routes.
- **Why:**
  - It costs about $0 at this scale.
  - **Live listeners** give the "near real time" UI with no WebSocket layer.
  - Security rules enforce per-user isolation.
  - TTL handles retention, and vector search is available later.
  - Every query is per user and ordered by time.
- **Alternatives:**
  - Cloud SQL Postgres: relational and full-text search, but $10–30/month always on, no live updates, and connection management.
  - AlloyDB / Spanner: overkill.
  - BigQuery: analytics, not a transactional store.
  - MongoDB Atlas: not GCP-native.
- **Consequences:**
  - No joins or full-text search. Search goes through Glean (Indexing API) and MCP keyword search.
  - Firestore can export to BigQuery if analytics are needed.

## ADR-003 · Pub/Sub as the event backbone
- **Decision:**
  - Webhooks verify the request, publish it and return 2xx.
  - The worker consumes from a push subscription with OIDC, exponential backoff, and a dead-letter topic after 5 attempts.
- **Why:**
  - Slack requires an answer within 3 s and Graph and Google expect quick 2xx replies.
  - Pub/Sub gives retries, failure isolation and fan-out for free (10 GiB/month free).
- **Alternatives:**
  - Process inside the webhook request: risks timeouts and lost events.
  - Cloud Tasks: point-to-point only, weak at fan-out.
  - Eventarc: an extra layer with no benefit here.
- **Consequences:**
  - Delivery is at least once, so every write must be idempotent. See ADR-005.

## ADR-004 · Python FastAPI backend + Expo (TypeScript) app
- **Decision:**
  - Backend: Python 3.12, FastAPI, Pydantic v2, managed with `uv`.
  - Client: Expo SDK 58 with Expo Router.
- **Why the backend is Python:**
  - It is the team's strongest language (GCP and ADK background).
  - Official SDKs exist for the hard parts: Teams SDK for Python (GA since May 2026), MCP Python SDK (`MCPServer`), `slack_sdk`, `google-cloud-*`, `imap-tools`.
- **Why the client is Expo:**
  - One codebase covers iOS, Android **and the web**, and the web build *is* the Teams tab, which maximises Phase 2 reuse.
  - The API's Pydantic models are the single source of truth: camelCase JSON plus OpenAPI.
- **Alternatives:**
  - TypeScript end to end: more type sharing, but slower for this team.
  - Flutter: no web reuse inside Teams.
  - Native Swift + Kotlin: twice the effort.
  - A PWA: no access to native signals such as the call log.

## ADR-005 · Connector plugin + "the webhook is a doorbell, the sync does the delivery"
- **Decision:**
  - One `Connector` base class with 8 implementations, looked up through a registry.
  - Push notifications only trigger `sync()` from a saved position (deltaLink, syncToken, UID or timestamp).
  - Item IDs are `signal + sha1(externalId)`.
- **Why:**
  - Push and poll share one code path.
  - A missed or repeated webhook can neither lose data nor create duplicates.
  - Adding a 9th signal means adding one class.
- **Alternatives:** processing webhook payloads directly. That breaks when payloads are partial (Graph basic notifications, Google's data-less pings) and needs separate recovery logic.
- **Consequences:**
  - Each connection has a mode: push, poll or device. If push setup fails, the connection switches to polling automatically.

## ADR-006 · Device signals: Siri via Apple Shortcuts, Android via a companion app
- **Decision:**
  - **Siri:**
    - "Hey Siri, Capture to SignalHub" runs an Apple Shortcut: Dictate Text, then POST to `/v1/ingest/device` with a per-user device token.
    - It also works from a Mac.
  - **Android:**
    - An Expo app with a local Kotlin module reads the call log and watches it with a ContentObserver, so a call is captured within seconds of ending.
    - On-device speech-to-text captures voice notes.
- **Why:**
  - iOS exposes **no** Siri history, call log or Mail API to third parties.
  - Google Assistant was removed from phones starting **Sept 2026** (replaced by Gemini), so Assistant App Actions are not a safe dependency.
  - Capture on the device is the only legitimate path.
- **Alternatives:**
  - A native Siri App Intent: better UX, but needs a paid Apple Developer account and an Xcode build. Planned upgrade.
  - SMS or notification-listener capture on Android: too invasive.
  - Google Assistant App Actions: being retired.
- **Consequences:**
  - The call-log permission is restricted on the Play Store, so the MVP ships as a sideloaded APK.
  - A production build would need a Play policy exception or would drop call logs.

## ADR-007 · Apple Mail = the iCloud mailbox over IMAP
- **Decision:**
  - IMAP over TLS to `imap.mail.me.com` with an **app-specific password**, polled every 60 s with a UID cursor.
  - The password is encrypted with KMS.
- **Why:**
  - "Apple Mail" is only an email client. Apple has no Mail API, so we read the mailbox behind it.
  - The same connector works for any IMAP account the user has added to Apple Mail.
- **Alternatives:**
  - Apple Mail rules running AppleScript on a Mac: needs a Mac that is always on.
  - IMAP IDLE on an always-on worker: seconds of latency, but a long-lived process. It is the planned upgrade.
- **Consequences:** up to 60 s of latency for Apple Mail.

## ADR-008 · Microsoft: one Entra app, Graph push + delta for Outlook, polling for Teams chats
- **Decision:**
  - Outlook Mail and Outlook Calendar use Graph change notifications (with lifecycle events and a 15-min renewal job) that trigger delta queries.
  - Teams chats are polled every 60 s with `/me/chats?$expand=lastMessagePreview`.
- **Why:**
  - Push for *all chats of a user* is not documented for delegated permissions, and polling is fully supported.
  - Microsoft says the Teams APIs are no longer metered (since 25 Aug 2025).
- **Alternatives:**
  - Application permission `Chat.Read.All` with tenant-wide subscriptions: needs admin consent and is over-broad for a per-user product.
  - One subscription per chat: only manageable for a handful of chats.
- **Consequences:** Teams has up to 60 s of latency. Upgrade to push when delegated support is confirmed.

## ADR-009 · Phase 2 surfaces: Teams tab = Expo web build, Teams bot = Teams SDK, Glean = MCP + Indexing API
- **Decision:**
  - **Teams tab:** the same Expo code, exported for web and hosted on Firebase Hosting. Provider sign-in opens through Teams `authentication.authenticate()` popups.
  - **Teams bot:** Teams SDK for Python, mounted on the same FastAPI app at `/api/messages`.
  - **Glean:**
    - A remote MCP server at `/mcp` (MCP Python SDK, Streamable HTTP, stateless), which Glean admins add as Actions.
    - Plus the Indexing API to make items searchable, each one visible only to its owner.
- **Why:**
  - Teams users never need the mobile app.
  - MCP is Glean's native way to add tools, and the same server also works in Claude, Copilot Studio and ChatGPT.
- **Alternatives:**
  - A separate React web app for Teams: duplicated UI.
  - Bot Framework SDK: superseded.
  - TeamsFx: deprecated.
  - Glean custom OpenAPI actions: also supported, but MCP is more reusable.
- **Consequences:**
  - Glean offers no self-serve tenant, so the MCP integration is demonstrated in MCP Inspector and Claude Code, with documented Glean admin steps.
  - Production Glean would use "OAuth User" sign-in through Entra ID.

## ADR-010 · Security model
- **Decision:**
  - Read-only, least-privilege scopes.
  - Per-user credentials encrypted with KMS in a server-only collection; app secrets in Secret Manager.
  - OIDC between services.
  - Hashed, revocable device and API tokens.
  - A signed, single-use OAuth `state` with PKCE.
  - Every webhook verified.
  - A 30-day TTL.
- **Why:** enterprise-grade defaults at no extra cost.
- **Alternatives:**
  - Secret Manager per user: about $0.06 per secret per month × 800 = $48/month.
  - Plaintext tokens: never acceptable.

## ADR-011 · Delivery tooling
- **Decision:**
  - Idempotent gcloud scripts (`bootstrap`, `push-secrets`, `deploy`, `wire`).
  - GitHub Actions CI: ruff, pytest, tsc and a web build.
  - Cloud Build for images.
- **Why:** the fastest path to a reproducible deploy within a 3-day build.
- **Alternatives:** Terraform and keyless CD through Workload Identity Federation. Both are the next step.
