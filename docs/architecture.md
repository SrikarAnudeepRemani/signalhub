# Architecture

## Goals and constraints
- Capture 8 heterogeneous signals in **near real time** into **one central store**, for **up to 100 users** (Phase 1).
- Offer the same features in the **mobile app**, **Microsoft Teams** and **Glean** (Phase 2), with as much **code reuse** as possible.
- Run on **GCP**, at the **lowest cost that is still a proper architecture**: serverless, secure, observable, and able to scale past 100 users without a redesign.

## Components
| Component | Runtime | Responsibility |
|---|---|---|
| `api` | Cloud Run (public), FastAPI | REST for the app and Teams tab, OAuth callbacks, provider webhooks, device ingest, Teams bot (`/api/messages`), MCP server (`/mcp`) |
| `worker` | Cloud Run (private, same image) | Pub/Sub push consumer: runs connectors, normalizes to `CapturedItem`, saves idempotently, updates stats, sends fan-out (Teams cards). Also runs the Scheduler jobs `/jobs/poll` and `/jobs/renew` |
| Pub/Sub `signal-events` | Managed | Decouples webhook replies from processing. Retries with backoff and sends failures to a dead-letter topic after 5 attempts |
| Cloud Scheduler | Managed | Every minute: poll due connections (Teams, Apple Mail, any push fallback). Every 15 min: renew Graph subscriptions and Google channels |
| Firestore | Managed | Users, connections (the live status board), items (the live feed, with 30-day expiry), secrets, routes |
| Cloud KMS | Managed | Encrypts per-user OAuth tokens and IMAP app passwords |
| Firebase Auth | Managed | Email/password sign-in; the backend verifies ID tokens |
| Firebase Hosting | Managed | The Expo web build (the Teams tab) plus the privacy and terms pages |
| Expo app | iOS / Android / web | Registration and login, signals board, live feed, connect flows, Android call-log module, voice notes |

## Connector model
```
Connector (base.py)
 ├─ begin_connect()     -> OAuth URL | form fields | device token
 ├─ complete_oauth/form -> encrypted credentials (SecretVault -> KMS)
 ├─ on_connected()      -> saved position + subscription/watch + small backfill
 ├─ sync()              -> pull everything since the saved position  <- called by push events AND polls
 ├─ handle(event)       -> default: sync(); Slack/device: the payload is the item
 ├─ renew()             -> renew Graph subscription / Google channel
 └─ disconnect()        -> unsubscribe, revoke, wipe secrets
```

| Signal | Mode | Saved position | Shared code |
|---|---|---|---|
| Slack | push (the event is the item) | (none) | `oauth.py` |
| Outlook Mail / Outlook Calendar | push → delta | `deltaLink` | `msgraph.GraphPushConnector` (one base for both) |
| Teams | poll | last message time | `msgraph.GraphClient` + `MicrosoftOAuthMixin` |
| Google Calendar | push → sync | `syncToken` | `oauth.py` |
| Apple Mail | poll | UIDVALIDITY + last UID | (none) |
| Siri / Android | device | (none) | `device.DeviceConnector` (one base for both) |

**Mode is set per connection.** If a push subscription cannot be created, the connector switches that connection to `poll`. It keeps capturing through the same `sync()` and shows a notice in the app.

## Flow 1: connecting a signal (OAuth)
```mermaid
sequenceDiagram
  participant U as User (app / Teams tab)
  participant A as api
  participant P as Provider (Slack/Microsoft/Google)
  participant Q as Pub/Sub
  participant W as worker
  participant F as Firestore
  U->>A: POST /v1/connections/{signal}/connect {returnTo}
  A->>F: routes/oauth:{nonce} (verifier, returnTo; single use, 15 min)
  A-->>U: authUrl (state = signed JWT carrying the nonce, PKCE challenge)
  U->>P: consent (system browser / Teams popup)
  P->>A: GET /oauth/callback/{provider}?code&state
  A->>P: exchange code (+PKCE verifier)
  A->>F: secrets/{uid}_{signal} (KMS ciphertext) · connections/{signal}=connected
  A->>Q: publish {type: connected}
  A-->>U: redirect to signalhub://connected (app) or /connected (web)
  Q->>W: push
  W->>P: initial delta / syncToken, create subscription / watch channel
  W->>F: cursor, subscription expiry, small backfill
  F-->>U: live listener: status "Connected", backfilled items appear
```

## Flow 2: push capture ("the webhook is a doorbell")
```mermaid
sequenceDiagram
  participant P as Provider
  participant A as api
  participant Q as Pub/Sub
  participant W as worker
  participant F as Firestore
  participant M as App / Teams tab
  P->>A: change notification
  A->>A: verify (clientState / channel token / Slack HMAC)
  A->>Q: publish {uid, signal, type: webhook}
  A-->>P: 2xx in < 100 ms
  Q->>W: push (OIDC)
  W->>P: GET changes since the saved position (token decrypted via KMS, cached 5 min)
  W->>F: create items (fixed ids) · update connection stats + latency
  F-->>M: onSnapshot -> item appears with "captured in 2.1 s"
```

## Flow 3: device capture (Siri / Android)
```mermaid
sequenceDiagram
  participant S as Siri Shortcut / Android app
  participant A as api
  participant Q as Pub/Sub
  participant W as worker
  participant F as Firestore
  S->>A: POST /v1/ingest/device (Bearer device token)
  A->>A: token hash -> user; connection must be connected
  A->>Q: publish {type: device, payload}
  A-->>S: 202
  Q->>W: push
  W->>F: voice_note / call item
```

## Reliability
| Concern | Mechanism |
|---|---|
| Provider timeouts (Slack 3 s) | Webhooks only verify and publish. The work happens in the worker |
| At-least-once delivery | Fixed item IDs (`create()` fails quietly on duplicates); events are processed idempotently |
| Missed webhooks | Every push signal has a saved position, so the next sync catches up. Graph `missed` lifecycle events trigger a sync |
| Expiring subscriptions | The renew job runs every 15 min for anything expiring within 30 min. Graph `reauthorizationRequired` / `subscriptionRemoved` are handled |
| Revoked consent | The provider returns 401, the connection is marked `error` ("Reconnect required") and the event is acknowledged |
| Poison messages | 5 attempts, then the dead-letter topic `signal-events-dlq`, which raises an alert |
| Push unavailable | The connection switches to 60 s polling automatically |

## Security
- **Authentication:**
  - Firebase ID tokens for the app and the Teams tab.
  - Personal API tokens for MCP clients.
  - Device tokens for Siri and Android, which can **only ingest**.
  - All tokens are random 256-bit values, stored as SHA-256 hashes.
- **Secrets:**
  - Per-user credentials are encrypted with KMS in `secrets/`, which clients can't read.
  - App secrets live in Secret Manager and are mounted into Cloud Run.
- **Network:** the worker is `--no-allow-unauthenticated`; only the invoker service account (Pub/Sub push and Scheduler, via OIDC) can call it.
- **Least privilege:**
  - Read-only scopes.
  - Each service account has only the roles it needs (Firestore user, Pub/Sub publisher, KMS encrypt/decrypt on one key, Secret Manager accessor).

## Scaling beyond 100 users
- Cloud Run scales horizontally. The caps (`max-instances=3`) are cost guards and can be raised.
- Firestore data is partitioned per user, and every query is per user, so no hot spots.
- **Next steps:**
  - Split fan-out into an `items-captured` topic.
  - Run an IMAP IDLE worker (Cloud Run worker pool) to replace polling.
  - Use Graph push for Teams chats where it is supported.
  - Fan Slack events out to multiple users in one workspace (`apps.event.authorizations.list`).
  - Pin Pub/Sub ordering keys to each connection.
