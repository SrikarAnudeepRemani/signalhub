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
  USERS ||--o{ CONNECTIONS : "one per signal"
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
  }
  CONNECTIONS {
    string signal PK "id from GET /v1/catalog, e.g. slack"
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
    list upcoming "calendars: the next meetings"
    bool canCreate "calendars: events may be created"
  }
  ITEMS {
    string id PK "signal_sha1(externalId)"
    string signal
    string category
    string kind "message | email | event | voice_note | call"
    string title
    string body "first 2,000 characters"
    map actor "name, address"
    timestamp occurredAt
    timestamp capturedAt
    int latencyMs
    bool backfill
    string sourceUrl
    map metadata "conversation | start, end, joinUrl | direction, durationSeconds"
    timestamp expireAt "deleted after this"
  }
  SECRETS {
    string id PK "uid_signal"
    string ciphertext "KMS-encrypted JSON credentials"
    map cursor "deltaLink | syncToken | lastUid | since"
    map subscription "graph id + clientState | google channel"
  }
  ROUTES {
    string key PK "graph:subId | gcal:channelId | slack:team:person:uid | tok:sha256 | oauth:nonce"
    string uid
    string signal
    string type
  }
```

| Path | Written by | Client access | Purpose |
|---|---|---|---|
| `users/{uid}` | API (register) | owner reads | Profile and settings |
| `users/{uid}/connections/{signal}` | API + worker | owner reads, **live** | Status of each signal. The document id is the signal id |
| `users/{uid}/items/{itemId}` | worker | owner reads, **live** | Captured items. Firestore deletes them after `expireAt` |
| `secrets/{uid}_{signal}` | API + worker | **none** | KMS ciphertext + sync cursor + subscription |
| `routes/{key}` | API + worker | **none** | Lookups by key: webhook → user, token hash → user, OAuth state. The keys of one Slack workspace start alike, so the worker finds everyone who connected it |
| `teams_refs/{uid}` | API (bot) | **none** | Conversation reference for proactive messages |
| `audit/{autoId}` | API + worker | **none** | Trail of connecting, disconnecting, creating events and deleting |
| `meta/stats` | API (transaction) | **none** | `userCount`, for the limit in `MAX_USERS` (100) |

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
- The server writes `expireAt` = capture time + `ITEM_RETENTION_DAYS` (30). A Firestore **TTL policy** deletes the item after that.
- **Disconnect with purge** deletes that signal's items.
- **Delete account** removes everything: connections, items, secrets, routes, Teams refs, the Firebase user, and the user's place in the user count.

## Writes and cost (100 users)
- **Items:** about 200 per user per day, so 20,000 a day.
- **Free tier:** 20,000 writes and 50,000 reads a day. Above that, a million writes cost about $1 to $2.
- **Idle checks write nothing** except the time of the next check.
- **Live updates:** each change is one read for each open app.
- The whole system costs about $13 a month at this size. See [architecture.md](architecture.md#cost).
