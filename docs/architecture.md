# Architecture

## Goals
- Capture very different signals in **near real time** into **one database**, for **up to 100 users**.
- Offer the same features in the app, in Microsoft Teams and in Glean, with as little separate code as possible.
- Run on Google Cloud at the lowest cost that is still a sound design: serverless, secure, and able to grow.

## Parts
| Part | Runs on | What it does |
|---|---|---|
| `api` | Cloud Run, public | REST for the app and the Teams tab, sign-in callbacks, webhooks, items from devices, Teams bot (`/api/messages`), MCP server (`/mcp`), signal list (`/v1/catalog`) |
| `worker` | Cloud Run, private, same image | Reads Pub/Sub messages, runs the connectors, saves items, updates the status, tells the Teams bot. Also runs the two scheduled jobs |
| `signal-events` | Pub/Sub | Sits between the webhook and the work. Failed work is tried 5 times, then kept in a dead-letter topic |
| `gmail-push` | Pub/Sub | Gmail puts its notifications here, and Pub/Sub sends them to the api |
| Two jobs | Cloud Scheduler | Every minute: check the signals without live notifications. Every 15 minutes: renew subscriptions that expire soon |
| Database | Firestore | Accounts, connection status, items, encrypted sign-in keys, and the lookup from webhook to user |
| Key | Cloud KMS | Encrypts every user's sign-in keys and app passwords |
| Accounts | Firebase Auth | Email and password sign-in. The API checks the token on every request |
| Website | Firebase Hosting | The web app, which is also the Teams tab and the iPhone Home Screen app |
| App | Expo | Overview, feed, signals and settings. On Android also phone calls and voice notes |

## One list of signals
Each connector declares its own name, group, sign-in, connect page and webhook. `registry.py` collects them, and
everything else reads that list.

```mermaid
flowchart LR
  C["connectors/*.py<br/>one file per signal"] --> R["registry.py"]
  R --> API["REST, webhooks, jobs"]
  R --> BOT["Teams bot"]
  R --> MCP["MCP server"]
  R --> CAT["GET /v1/catalog"] --> APP["app, website, Teams tab"]
```

The app starts with a copy made by the same server code, then refreshes it. So the first page does not wait for the
network, and a new signal appears without a new version of the app. See [adding-a-signal.md](adding-a-signal.md).

## Connectors
```
Connector                  one signal: info, setup(), sync(), handle(), disconnect()
 ├─ OAuthConnector         sign-in window, tokens, refresh
 │   └─ GoogleConnector    Google's sign-in, shared by its signals
 ├─ PushConnector          subscribe, renew, or check every minute when the provider refuses
 ├─ CalendarConnector      events as items, and the next meetings
 ├─ DeviceConnector        a key for a device that sends its own items
 └─ GraphDeltaConnector    Microsoft Graph: notification, then "what changed since the last time?"
```

| Signal | Built from | Notification | Saved position |
|---|---|---|---|
| Slack | OAuth | the event is the item | none |
| Microsoft Teams | OAuth + Push (Microsoft) | one subscription for all chats of the user | time of the last message |
| Outlook Mail | GraphDelta | Graph subscription | `deltaLink` |
| Outlook Calendar | Calendar + GraphDelta | Graph subscription | `deltaLink`, and the end of its one-year window |
| Gmail | Google + Push | Gmail watch, through Pub/Sub | `historyId` |
| Google Calendar | Calendar + Google + Push | Google channel | `syncToken` |
| Apple Mail | form with app password | none, checked every minute | last message number |
| Apple Siri, Google Android | Device | the request is the item | none |

**Live or checked is decided per connection.** When a subscription can't be created, that connection is checked
every minute with the same `sync()`, and the app shows a note.

## Connecting a signal
```mermaid
sequenceDiagram
  participant U as Person (app or Teams tab)
  participant A as api
  participant P as Slack, Microsoft or Google
  participant W as worker
  participant F as Firestore
  U->>A: connect
  A->>F: remember this attempt (one use, 15 minutes)
  A-->>U: address of the sign-in page
  U->>P: sign in and allow reading
  P->>A: callback with a code
  A->>P: exchange the code for tokens
  A->>F: encrypted tokens, status "connected"
  A->>W: connected (Pub/Sub)
  W->>P: set the starting position and subscribe
  W->>F: position, expiry, a few recent items
  F-->>U: the card turns to "Connected" by itself
```

## Capturing an item
```mermaid
sequenceDiagram
  participant P as Provider
  participant A as api
  participant Q as Pub/Sub
  participant W as worker
  participant F as Firestore
  participant U as App or Teams tab
  P->>A: something changed
  A->>A: is it really the provider?
  A->>Q: publish
  A-->>P: answer at once
  Q->>W: deliver
  W->>P: what is new since the saved position?
  W->>F: save items, position and speed
  F-->>U: the item appears, with its capture time
```
Siri and Android send the item itself to `/v1/ingest/device` with a key that belongs to one signal. From Pub/Sub on,
the path is the same.

**Several people in one Slack workspace.** Slack sends a message once and names only one of the people who connected.
The worker asks Slack who is in that conversation and passes the message on to the others who connected. It asks every
time, so nobody gets messages from a conversation they have left.

## Creating an event
The app and assistants use the same service, `core/services/events.py`. It checks the permission and the form, and creates
the event directly at Google or Microsoft. SignalHub stores nothing itself: the event comes back through the normal
capture, like every other one.

## What happens when something fails
| Problem | Answer |
|---|---|
| A provider wants an answer within seconds (Slack: 3) | The webhook only checks and publishes. The work happens in the worker |
| The same event arrives twice | The item id is made from the provider's id, so the second one changes nothing |
| A notification gets lost | The next sync starts from the saved position and finds the item |
| A person presses **Create** twice | The form's id goes to Google and Microsoft too, so it stays one event |
| A subscription is about to expire | The renew job looks every 15 minutes |
| A person removed the access | The status becomes "Needs attention", with a button to reconnect |
| An event keeps failing | After 5 tries it goes to the dead-letter topic |
| The database is busy for a moment | Items are saved before the new position, so the next try finds them again |
| A sign-in is started and not finished | The signal that is already connected keeps working |
| The provider refuses live notifications | That connection is checked every minute |

## Security
- **Who may do what:** Firebase tokens for people, personal keys for assistants, and device keys that can only add
  items. Keys are random, stored as hashes, and can be removed.
- **Sign-in keys of the connected apps:** encrypted with KMS, in a collection that no client can read.
- **Server keys:** in Secret Manager. The server does not start on Cloud Run with the public test key.
- **Worker:** only Pub/Sub and the scheduler can call it.
- **Least access:** read-only permissions at the providers, and only the needed roles for each service account. Creating
  events is a separate permission, asked for when a person first uses it, and disconnecting ends it.
- **Assistants cannot invite guests.** They read text from strangers, and such a text could ask them to send data out.
- **Mail servers** have to show a valid certificate before a password is sent, and may not be inside our own network.
- **Gmail notifications** carry a token signed by Google. Only our own Pub/Sub subscription is accepted.
- **One Google permission per person:** disconnecting Gmail keeps Google Calendar working, and the reverse. Two SignalHub
  users with the same Google account still share it: when one gives up the access, the other has to connect again.
- **Known limit:** a sign-in link works for anyone who opens it within 15 minutes. Before real use, a page before the
  sign-in should say which SignalHub account it belongs to.

## Cost
Calculated from list prices for 100 users with every signal connected: about **$13 a month**. The largest part is
checking 100 Apple mailboxes every minute. Everything else stays within or near the free tiers, because Cloud Run
costs nothing when idle and live updates are small reads. A warm server for a demo day adds $0.32 a day.

## Growing beyond 100 users
- Cloud Run adds instances by itself. `max-instances=3` is only a cost guard.
- All data is stored per user, and every query is per user, so there is no shared bottleneck.
- Next step: keep one open connection per mailbox instead of checking every minute (IMAP IDLE).
