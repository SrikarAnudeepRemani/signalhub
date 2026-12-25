# SignalHub

**Every message, email, call and meeting in one place, seconds after it happens.**

SignalHub captures what is new in 9 apps and keeps it in one private feed. People use it in three places:
- the **SignalHub app** on Android, on iPhone (from the Home Screen) and on the web;
- **Microsoft Teams**, as a tab and a bot;
- **Glean** and other AI assistants, through an MCP server.

| Group | Signal | How it is captured | Speed |
|---|---|---|---|
| Messages | **Slack** | Slack sends each message as an event | live |
| | **Microsoft Teams** | One Microsoft Graph subscription for all chats of the user | live |
| Email | **Outlook Mail** | A Graph notification starts a sync of what changed | live |
| | **Gmail** | A Google notification starts a sync of what was received or sent | live |
| | **Apple Mail** | The mailbox behind it (iCloud or another) over IMAP | every minute |
| Calls and notes | **Apple Siri** | "Hey Siri, Capture to SignalHub" runs a shortcut that sends the note | live |
| | **Google Android** | The app on the phone sees each call in the call log, and writes down spoken notes | live |
| Calendar | **Google Calendar** | A Google notification starts a sync of what changed | live |
| | **Outlook Calendar** | A Graph notification starts a sync of what changed | live |

Every item stores the time between the event and its capture, and the app shows it. The first measurements with real
accounts: 1 to 3 s for Slack, Teams and both calendars, 7 s and 14 s for two emails in Outlook, and about a minute for
Apple Mail. If a provider refuses live notifications, SignalHub checks that signal every minute instead and says so in
the app.

## Architecture

![Signals send a notification to the API. A queue passes it to the worker, which reads what is new and saves it once in Firestore. The app, Microsoft Teams and Glean show it.](docs/architecture.png)

**A notification is only a doorbell.** It starts a sync from a saved position, and scheduled checks use the same
sync. So a lost notification loses nothing, and a repeated one stores nothing twice. Slack and the devices are the
exception: they send the item itself, and Slack sends it again when it gets no answer.

More: [architecture](docs/architecture.md) · [database](docs/database.md) · [decisions](docs/decisions.md)

## Phase 1: the app
- **Accounts.** Sign-up and login, with a limit of 100 users.
- **Overview.** Today's numbers, activity over 24 hours or 7 days, the next meetings, and the health of every signal.
  **New event** adds an event to the person's own Google or Outlook calendar (website and Teams tab).
- **Feed.** Everything captured, newest first, with filters, search and a link to the original.
- **Signals.** Connect and disconnect each one. Six use the provider's sign-in page, Apple Mail uses an app
  password, Siri uses a personal key, and Android asks for permission on the phone.
- **Light and dark theme**, on phone, tablet and computer.

## Phase 2: the same features in Teams and Glean
- **Teams tab.** The same code as the app, built for the web. Nobody has to install the mobile app.
- **Teams bot.** `today`, `status`, `recent`, `search`, `connect`, `disconnect`, and `notify on` for a message when
  something new arrives.
- **Glean.** A remote MCP server at `/mcp` with 8 tools: list, check, connect and disconnect signals, the overview,
  recent items, search, and creating an event. `glean/index_items.py` can also add items to Glean's own search, visible only to their owner.
  Glean has no free account, so the demo shows the same server in Claude Code and MCP Inspector.
  See [glean/README.md](glean/README.md).

## One file per signal
A connector declares everything about its signal: name, group, sign-in, connect page, webhook and how to read its
items. All screens, the bot and the assistants read that one list. Adding a signal takes one new file, one line in
the registry and a logo, and [a test](backend/tests/test_new_signal.py) proves it with a made-up signal.
See [docs/adding-a-signal.md](docs/adding-a-signal.md).

| Written once | Used by |
|---|---|
| `app/core/services` | REST, webhooks, scheduled jobs, the Teams bot and the MCP server |
| The app's screens | Android, iPhone, web and the Teams tab |
| Sign-in with token refresh | Slack, Microsoft and Google |
| Subscribe, renew, or fall back to checking | every signal with notifications |
| Connect pages (form, key, phone) | every signal that needs more than a sign-in window |

## Technology
| Part | Choice | Why |
|---|---|---|
| Servers | Cloud Run, two services from one image | No cost when idle, HTTPS included, nothing to maintain |
| Events | Pub/Sub | Webhooks answer at once. Failed work is tried again, then kept for inspection |
| Database | Firestore | Live updates in the app, access rules per user, automatic deletion of old items |
| Backend | Python 3.12, FastAPI | Official libraries for Teams, MCP, Slack and Google Cloud |
| App | Expo SDK 58, React Native, TypeScript | One codebase for the phone, the web and the Teams tab |
| Security | Cloud KMS, Secret Manager, Firebase Auth | Sign-in keys are encrypted, and there are no key files |

**Cost:** about $13 a month for 100 users with every signal connected, calculated from list prices. The largest part
is checking 100 Apple mailboxes every minute. A small team stays within or near the free tier.

## Try it
No cloud account needed: this keeps everything in memory.
```bash
cd backend && uv sync && uv run pytest -q
LOCAL_MODE=1 ROLE=all uv run uvicorn app.main:app --port 8000
API=http://localhost:8000 ./scripts/smoke.sh      # in a second terminal, from the repository root
```
With the real app and real accounts on your own computer: [docs/local-testing.md](docs/local-testing.md).

To put it online, follow [docs/setup.md](docs/setup.md). In short:
```bash
export PROJECT_ID=my-project
./infra/bootstrap.sh                              # services, database, keys, permissions
cp backend/.env.example backend/.env              # fill in the keys of your Slack, Microsoft and Google apps
./infra/push-secrets.sh && ./infra/deploy.sh && ./infra/wire.sh
cd mobile && npx expo export -p web && cd ..
uv run --project backend python infra/deploy_web.py
```

```
backend/   API and worker, connectors, tests
mobile/    the app (Android, iPhone, web, Teams tab)
infra/     setup and deploy scripts, database rules and indexes, Android build
teams/     Teams app package
glean/     Glean setup and publisher
docs/      architecture, database, decisions, adding a signal, setup, demo script
```

## Security and privacy
- SignalHub asks for read access only. Creating calendar events is a separate permission, asked for when a person first
  uses it. SignalHub never changes or deletes anything in the connected apps.
- An AI assistant can create events but cannot invite guests: a message it reads could otherwise trick it into sending
  data to a stranger.
- Sign-in keys are encrypted with Cloud KMS, in a collection that no client can read.
- Every webhook is checked: Slack's signature, Google's signed token for Gmail, and a secret of our own for Microsoft and Google Calendar.
- People can read only their own data. Database rules enforce it, not only the app.
- Device and assistant keys are stored as hashes and can be removed at any time. A device key can only add items.
- At most 2,000 characters of text per item, and no attachments. Items are deleted after 30 days (`ITEM_RETENTION_DAYS`).
  Deleting an account deletes everything.

## Limits
- **Apple** has no interface for Siri history or Apple Mail. SignalHub uses a shortcut and the mailbox itself.
- **Android** call-log access is restricted in the Play Store, so the app is installed from the website.
- **Google sign-in** is not verified by Google: people see a warning first, and at most 100 can connect. In testing mode only
  listed test users can connect, and they sign in again after 7 days. A public launch needs Google's review for Gmail.
- **Events** can be created, but not changed or deleted. All-day and repeating events are not supported yet.
- **Next:** single sign-on in Teams, instant capture for Apple Mail (IMAP IDLE), and a native Siri action.

## Built with AI
Planned, researched, written and tested with Claude Code. How, and what it got wrong:
[docs/ai-native-development.md](docs/ai-native-development.md).
