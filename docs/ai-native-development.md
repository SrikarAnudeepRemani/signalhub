# AI-native development

SignalHub was built in 3 days, with AI in every stage of the lifecycle: research, design, coding, testing, review and documentation. A human made every decision.

## Tools
| Stage | Tool | How it was used |
|---|---|---|
| Research | **Claude** (web research inside Claude Code) | Checked what each API *actually* allows today, before designing anything. See the findings below |
| Design | **Claude Code plan mode + a "grill-me" session** | Drafted the plan. Then Claude questioned every branch of the design: deadline, tenant access, devices, language, database, priorities when short on time. The answers became the ADRs |
| SDK checks | Claude Code + the installed packages | Read the *installed* SDK sources (Teams SDK 2.3, MCP 2.3, expo-modules-core, Firebase 13) instead of trusting training data. This caught the MCP v2 rename `FastMCP → MCPServer`, the DNS-rebinding default that only allows localhost, and the Firebase RN export issue |
| Coding | **Claude Code** in VS Code, with `CLAUDE.md` conventions | Small vertical slices, each written together with its tests |
| Testing | pytest + respx (mocked provider APIs), MCP JSON-RPC test, `tsc`, web export | AI-written tests built from recorded payload samples |
| Review | Claude Code `/code-review` + `/security-review`; **Gemini Code Assist** GitHub app on PRs | Two AI reviewers from different model families, then a human review |
| Docs | Claude Code | Drafted the README, architecture (Mermaid), database design, ADRs and runbooks. A person edited them |

## Process for every change
1. **Spec / ADR:** the AI drafts the options, and a person decides.
2. **Plan:** Claude Code plan mode lists the files, risks and checks.
3. **Implement:** AI writes the code *and* fixture-based tests in the same change.
4. **Self-review:** `/code-review` checks correctness and `/security-review` checks auth, tokens and webhooks.
5. **PR:** the Gemini Code Assist review runs automatically. A person reviews and merges.
6. **CI gate:** ruff, pytest, tsc and the Expo web build must all pass.
7. **Deploy:** `infra/deploy.sh` builds once with Cloud Build and deploys to Cloud Run.

## Where AI changed the outcome (examples)
- **Research avoided dead ends:**
  - Google Assistant was removed from phones from Sept 2026, so the Android voice design avoids Assistant App Actions.
  - Slack's 2025 limits for non-Marketplace apps (1 request/min, 15 messages) ruled out history polling, so we use the Events API.
  - Microsoft's Teams licensing page says the Teams APIs are no longer metered. Delegated push for all of a user's chats is not documented, so Teams chats are polled.
  - The Microsoft 365 developer sandbox is restricted, so we use the Business Basic trial.
  - Glean lets admins add remote MCP servers as actions, which became the Glean integration.
- **Checking the installed SDKs caught several bugs before runtime:**
  - MCP 2.x renamed `FastMCP` to `MCPServer` and turns on localhost-only host checks by default. That would have rejected every Cloud Run request.
  - FastAPI 0.168 includes routers lazily.
  - `gcloud run deploy` does not allow `--env-vars-file` together with `--update-env-vars`.
  - Firebase 13's `firebase/auth` umbrella package has no React Native export.
- **The grill session** turned an open-ended brief into a scoped 3-day plan, including the "if late, protect all 8 signals" rule.

## Quality signals
- **Backend:** 26 automated tests, green, covering:
  - Slack signature checks and replay handling;
  - the Graph validation handshake and spoofed `clientState`;
  - the Google channel token;
  - idempotency;
  - the user cap;
  - device tokens;
  - OAuth state replay and tampering;
  - the polling job;
  - revoked-token handling;
  - the MCP endpoint end to end.
- **Mobile:** strict TypeScript, plus a web export build in CI.
- **Lint:** ruff, clean across the backend.

_Add to this section after the PRs are reviewed: the number of AI review findings fixed and the time saved._
