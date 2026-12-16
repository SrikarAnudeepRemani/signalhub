# Database design (Firestore, Native mode, us-central1)

## Why Firestore
| Need | Firestore | Cloud SQL Postgres (alternative considered) |
|---|---|---|
| Live status and feed in the app and Teams tab | **Built-in live listeners** (`onSnapshot`) | Needs polling, SSE or WebSockets |
| Cost at 100 users | **≈ $0** (free tier) | About $10–30 per month, always on |
| Per-user isolation | **Security rules** checked on every client read | Done in application code only |
| Access pattern | Every query is per user, newest first, optionally by signal or category | Same |
| Ops | Serverless, scales automatically | Instance sizing, connections, migrations |
| Weak spots | No joins or full-text search | Strong at both |

These weak spots don't matter here. All data belongs to one user, so there are no joins to do. Search is handled by Glean (the Indexing API), and MCP uses a keyword search. Firestore vector search with embeddings is the next step.

## Collections
```mermaid
erDiagram
  USERS ||--o{ CONNECTIONS : "has (max 8)"
  USERS ||--o{ ITEMS : captures
  CONNECTIONS ||--|| SECRETS : "credentials + cursor"
  CONNECTIONS ||--o{ ROUTES : "webhook ids / device tokens"
  USERS ||--o{ ROUTES : "personal API tokens"
  USERS ||--o| TEAMS_REFS : "bot conversation"
  USERS ||--o{ AUDIT : "connect / disconnect"

  USERS {
    string uid PK
    string email
    string displayName
    timestamp createdAt
    int retentionDays
  }
  CONNECTIONS {
    string signal PK "slack | teams | outlook_mail | apple_mail | siri | android | google_calendar | outlook_calendar"
    string userId
    string category "messaging | email | voice | calendar"
    string mode "push | poll | device"
    string status "pending | connected | error | disconnected"
    string accountLabel
    int itemCount
    int avgLatencyMs
    timestamp lastEventAt
    timestamp nextPollAt
    timestamp subscriptionExpiresAt
    string lastError
    string notice
  }
  ITEMS {
    string id PK "signal_sha1(externalId)"
    string signal
    string category
    string kind "message | email | event | voice_note | call"
    string title
    string body "snippet <= 2 KB"
    map actor "name, address"
    timestamp occurredAt
    timestamp capturedAt
    int latencyMs
    bool backfill
    string sourceUrl
    map metadata
    timestamp expireAt "TTL"
  }
  SECRETS {
    string id PK "uid_signal"
    string ciphertext "KMS-encrypted JSON credentials"
    map cursor "deltaLink | syncToken | lastUid | since"
    map subscription "graph id + clientState | google channel"
  }
  ROUTES {
    string key PK "graph:subId | gcal:channelId | slack:team:user | tok:sha256 | oauth:nonce"
    string uid
    string signal
    string type
  }
```

| Path | Written by | Client access | Purpose |
|---|---|---|---|
| `users/{uid}` | API (register) | owner reads | Profile and settings |
| `users/{uid}/connections/{signal}` | API + worker | owner reads, **live** | Status board (8 fixed doc IDs) |
| `users/{uid}/items/{itemId}` | worker | owner reads, **live** | Captured items; `expireAt` TTL = 30 days |
| `secrets/{uid}_{signal}` | API + worker | **none** | KMS ciphertext + sync cursor + subscription |
| `routes/{key}` | API + worker | **none** | O(1) lookups: webhook → user, token hash → user, OAuth state |
| `teams_refs/{uid}` | API (bot) | **none** | Conversation reference for proactive messages |
| `audit/{autoId}` | API + worker | **none** | Connect / disconnect / delete trail |
| `meta/stats` | API (transaction) | **none** | `userCount` → **100-user cap** |

## Example documents
```jsonc
// users/u_123/connections/outlook_mail
{ "userId": "u_123", "signal": "outlook_mail", "category": "email", "mode": "push", "status": "connected",
  "accountLabel": "alex@contoso.onmicrosoft.com", "itemCount": 42, "avgLatencyMs": 2140,
  "lastEventAt": "2026-12-15T09:31:07Z", "subscriptionExpiresAt": "2026-12-18T07:11:00Z", "lastError": null }

// users/u_123/items/outlook_mail_5f1c... (id = signal + sha1(Graph message id) -> idempotent)
{ "signal": "outlook_mail", "category": "email", "kind": "email", "title": "Budget approved",
  "body": "Good news - the Q3 budget is approved...", "actor": { "name": "CFO", "address": "cfo@contoso.com" },
  "occurredAt": "2026-12-15T09:31:05Z", "capturedAt": "2026-12-15T09:31:07Z", "latencyMs": 2140,
  "backfill": false, "sourceUrl": "https://outlook.office.com/...", "expireAt": "2027-01-14T09:31:07Z" }

// secrets/u_123_outlook_mail  (server-only)
{ "ciphertext": "CiQA...base64...", "cursor": { "deltaLink": "https://graph.microsoft.com/v1.0/me/mailFolders/inbox/messages/delta?$deltatoken=..." },
  "subscription": { "id": "7f1e...", "clientState": "<random>", "expiresAt": "2026-12-18T07:11:00Z" } }
```

## Indexes (`infra/firestore.indexes.json`)
- `items`: (signal ↑, occurredAt ↓) and (category ↑, occurredAt ↓). These serve the feed filters.
- `connections` collection group: (mode, status, nextPollAt). This serves the poll job.
- `connections` collection group: (status, subscriptionExpiresAt). This serves the renew job.

## Security rules (`infra/firestore.rules`)
- Owners can **read** their own `users/{uid}`, `connections` and `items`.
- Clients can't **write** anywhere; all writes go through the backend (Admin SDK).
- Everything else is server-only.

## Retention and deletion
- A Firestore **TTL policy** on `items.expireAt` deletes items automatically after 30 days.
- **Disconnect with purge** deletes that signal's items.
- **Delete account** removes everything: connections, items, secrets, routes, Teams refs, the Firebase user, and the user's slot in the 100-user count.

## Write volume and cost (100 users)
- **Estimate:** about 200 items per user per day = 20k item writes per day, plus throttled stats writes.
- **Free tier:** 20k writes per day.
- **Above it:** about $0.18 per 100k writes, which works out to **< $1/month**.
- **Live listeners:** each change is one read per open client. That is well within the 50k free reads per day.
