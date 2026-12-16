# AI-native development

SignalHub was built in 3 days with Claude Code in every stage: research, design, code, tests, deployment and
documents. A person set the goals, made the decisions, owned the accounts and approved every step that others can see.

## Who did what
| Stage | Claude Code | The person |
|---|---|---|
| Research | Read the providers' current documentation before anything was designed | Chose what matters for the assignment |
| Design | Plan mode: options, risks, cost, checks. Asked questions until the open points were decided | Answered, changed and approved each plan |
| Code | Wrote small pieces together with their tests, following the rules in [CLAUDE.md](../CLAUDE.md) | Tried the result and said what was not good enough |
| Cloud | Wrote and ran the scripts for Google Cloud, the website and the Android build | Created the accounts, signed in, approved spending |
| Review | `/code-review` and `/security-review` on the changes | Reads and merges the pull requests |
| Documents | Wrote them from the code and the decisions | Reads them |

## How one change is made
1. **Plan.** What changes, what can go wrong, how it will be checked. Nothing is edited before the plan is approved.
2. **Build.** Code and tests in the same change. Provider answers are recorded samples, so tests need no account.
3. **Check.** Lint, tests, types, website build, then a click-through in a real browser with pictures on phone,
   tablet and computer, in both themes.
4. **Put online.** One script. Then a live check creates an account, captures a note, finds it through search and
   MCP, and deletes everything again.
5. **Review.** A pull request with automatic tests. A person merges it.

## Where it changed the result
- **Dead ends avoided by reading first.**
  - Google Assistant has been leaving phones since September 2026, so Android voice notes do not depend on it.
  - Slack allows apps outside its marketplace one history request a minute. SignalHub uses Slack's events instead.
  - Glean accepts remote MCP servers, so one server works for Glean, Claude and Copilot.
- **Libraries checked as installed, not from memory.** The MCP library had renamed its main class and accepts only
  local requests by default. On Cloud Run, every request would have been refused.
- **One question changed the design.** "Is anything hardcoded?" led to the one signal list described in
  [ADR-012](decisions.md).

## What it got wrong, and what caught it
| Mistake | Caught by | Now |
|---|---|---|
| The documents said that a new signal needs one class. It needed changes in 8 files | The question above | One file, and a test with a made-up ninth signal |
| The setting for how long items are kept did nothing | Reading the code for that question | It works, with a test |
| Teams was planned as a check every minute | A test with a real account | Live notifications, with the check as fallback |
| A failed deployment looked like a success, because only the end of its output was read | The live check did not find the new feature | The script's result is checked, and the live check runs after every deployment |
| The Teams bot trusted an email address that nobody had checked | Planning the last step | It compares the Microsoft account itself |
| When two people connected the same Slack workspace, only one of them got each message | `/code-review` | Everyone in the conversation gets it |
| The mail library accepted any server certificate | `/code-review` | Only valid ones |
| The website labelled the Siri shortcut as a web page, so Safari showed unreadable text | The first click by a person | It downloads, checked with Safari's engine |
| When the job that runs every minute started late, the next one skipped its check. An email took up to two minutes | Real emails and the server's log | Every minute, with a test |
| The bot's first message loaded a large library, and the worker did nothing else for 15 s | The first real Slack message of the day | Two plain requests, with a test |

The lesson: an AI assistant sounds equally sure when it is right and when it is wrong. Tests, real accounts, direct
questions and a separate review found the mistakes.

## The code review in numbers
| Check | Scope | Result |
|---|---|---|
| `/code-review` | All server code | 10 findings, all real: lost items, stopped signals and one missing certificate check. All fixed |
| `/security-review` | The changes of pull request 3 | No serious finding |
| Automatic tests | Every pull request | Must pass before a person merges |

Every fix came with a test that fails on the old code. The results are in the comments of
[pull request 3](https://github.com/SrikarAnudeepRemani/signalhub/pull/3).

## What guards the code now
- About 100 backend tests: webhook signatures, replayed events, sign-in attempts, revoked access, the user limit,
  retention, the Teams bot and the MCP server.
- A test that fails when shared code names a signal, when the app's copy of the list is out of date, or when an
  address of one deployment is written into the code.
- Strict types in the app, and lint for the backend.
- GitHub runs all of this for every pull request.
