# Live demo script (~10 min)

## The day before
- [ ] Check **Gmail** and **Google Calendar**: in Testing mode their sign-in ends after 7 days.
- [ ] Run `MIN_INSTANCES=1 PROJECT_ID=... ./infra/deploy.sh` so there are no cold starts during the demo.
- [ ] Every signal shows **Connected** on the Signals page.
- [ ] The mailbox connected as **Apple Mail** holds no private emails, because the Feed shows them.
- [ ] The Teams app opens: the tab loads and the bot answers `status`.
- [ ] Your personal MCP token is ready; MCP Inspector or Claude Code is configured.
- [ ] **Record a backup video** of the full flow: QuickTime on the Mac + iPhone screen recording.
- [ ] Open the browser profiles: M365 *colleague* (Teams + Outlook), Slack second account, Gmail (to email iCloud).

## Flow
1. **Problem and architecture (1 min).** Open the README diagram:
   - "8 signals, one list, one pipeline, one database."
   - "The webhook is a doorbell, the sync does the delivery."
2. **Phase 1: the app (5 min).** On the iPhone, opened from the Home Screen:
   1. **Register** a new user → empty **Signals** board. At most 100 users can register.
   2. **Connect Slack** → the card turns to *Connected* by itself. It can be the same Slack account as the main user's:
      both get the messages. Connect nothing else here, because Google ends both connections when one is removed.
   3. **Disconnect** Slack again → the card changes, and new messages no longer arrive for this user.
   4. **Live captures.** Log in as the main user, where every signal is connected. Open **Feed** and trigger each one:

      | Trigger | Expected result |
      |---|---|
      | Post in Slack `#demo` from the second account | In 1 to 2 s, with the capture time next to it (measured: 1.3 s) |
      | Send an email from the colleague to Outlook | Within 15 s (measured: 7 s and 14 s) |
      | Create a Google Calendar event | In a few seconds (measured: 1.6 s) |
      | Create an Outlook Calendar event | In a few seconds (measured: 1.1 s) |
      | Colleague sends a Teams chat | In a few seconds (measured: 2.8 s) |
      | Email the Apple Mail mailbox | In about a minute (measured: 69 s) |
      | **"Hey Siri, Capture to SignalHub"** → "Follow up with Priya on pricing" | ~1 s |
      | **Call the Android phone from the iPhone** and hang up | The Android app shows "Missed call from …" within seconds |

3. **Phase 2: Microsoft Teams (2 min).** No mobile app involved:
   - Open the **SignalHub** tab in Teams: the same board and feed, built from the same code.
   - Chat with the bot: `status`, `recent slack`, `search budget`.
   - Show a proactive "new item captured" card arriving.
4. **Phase 2: Glean / MCP (1 min).**
   - In **MCP Inspector** (or Claude Code): `list_signals`, `get_recent_items`, then ask "What did I miss today?"
   - Show [glean/README.md](../glean/README.md): Glean admin → Actions → add this same remote MCP server.
5. **Wrap-up (1 min):**
   - Cost: about $13 a month for 100 users (calculated).
   - Security: encrypted sign-in keys, private worker, hashed keys, items deleted after 30 days.
   - AI-native process.
   - Honest limits and next steps.

## If something fails live
- **A webhook doesn't fire:** tap the round arrow on that card. The same sync code runs, which also demonstrates the fallback.
- **A provider is down:** switch to the backup video for that segment.
