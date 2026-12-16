# Live demo script (~10 min)

## The day before
- [ ] Reconnect **Google Calendar**: Testing-mode refresh tokens expire after 7 days.
- [ ] Run `MIN_INSTANCES=1 PROJECT_ID=... ./infra/deploy.sh` so there are no cold starts during the demo.
- [ ] Every signal shows **Connected** on the Signals page.
- [ ] The Teams app opens: the tab loads and the bot answers `status`.
- [ ] Your personal MCP token is ready; MCP Inspector or Claude Code is configured.
- [ ] **Record a backup video** of the full flow: QuickTime on the Mac + iPhone screen recording.
- [ ] Open the browser profiles: M365 *colleague* (Teams + Outlook), Slack second account, Gmail (to email iCloud).

## Flow
1. **Problem and architecture (1 min).** Open the README diagram:
   - "8 signals, one list, one pipeline, one database."
   - "The webhook is a doorbell, the sync does the delivery."
2. **Phase 1: the app (5 min).** On the iPhone, opened from the Home Screen:
   1. **Register** a new user (shows the 100-user cap) → empty **Signals** board.
   2. **Connect Slack** (sign-in in the system browser) → the board flips to *Connected* live.
   3. **Live captures.** Switch to the **Feed** tab and trigger each one:

      | Trigger | Expected result |
      |---|---|
      | Post in Slack `#demo` from the second account | Appears in ~2 s with a "⚡ captured in 1.8 s" badge |
      | Send an email from the colleague to Outlook | ~3 s |
      | Create a Google Calendar event | ~5 s |
      | Create an Outlook Calendar event | ~3 s |
      | Colleague sends a Teams chat | Within seconds |
      | Email the Apple Mail mailbox | Within a minute |
      | **"Hey Siri, Capture to SignalHub"** → "Follow up with Priya on pricing" | ~1 s |
      | **Call the Android phone from the iPhone** and hang up | The Android app shows "Missed call from …" within seconds |

   4. **Disconnect** one signal → the status flips, and a new message in that signal is *not* captured.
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
