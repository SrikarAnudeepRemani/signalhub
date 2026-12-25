# Setup runbook (zero to live demo)

> Want to try it on your Mac first? See [local-testing.md](local-testing.md). Stage A needs no accounts at all.

Follow the steps in order; later steps depend on values from earlier ones.

**Rules for secrets:**
- Store every ID and secret in a password manager **the moment it is shown**. The Entra and Google client secrets are shown only once.
- Never commit secrets, and never paste them into chat. They go in `backend/.env` (git-ignored), and `infra/push-secrets.sh` uploads them to Secret Manager.

## 0. Tools (Mac)
| Tool | Install / command |
|---|---|
| Cloud SDK | `gcloud auth login && gcloud auth application-default login` |
| Node 22 + uv | Already installed |
| Firebase CLI | `npx firebase-tools login` (no global install needed) |

## 1. Work out your API URL first
Cloud Run URLs are predictable, so you can register them with Slack, Microsoft and Google **before** the first deploy:
```bash
export PROJECT_ID=<your-project-id>
export API=https://signalhub-api-$(gcloud projects describe $PROJECT_ID --format='value(projectNumber)').us-central1.run.app
echo $API
```
| Where | Value |
|---|---|
| OAuth redirect URIs | `$API/oauth/callback/slack` · `$API/oauth/callback/microsoft` · `$API/oauth/callback/google` |
| Slack Events URL | `$API/webhooks/slack` |
| Teams bot endpoint (section 9) | `$API/api/messages` |
| MCP server (Glean / Claude) | `$API/mcp` |
| Web app / Teams tab | `https://$PROJECT_ID.web.app` (tab entry `/teams`) |

## 2. Microsoft 365 trial + Teams (do this FIRST: Teams settings can take hours to apply)
1. **Start the trial.**
   - Go to microsoft.com → Microsoft 365 **Business Basic** → *Try free for one month*. If there's no Basic trial, take Business Standard.
   - Create the tenant `<name>.onmicrosoft.com` and the admin user `you@<name>.onmicrosoft.com`, then complete the card check.
2. **Turn off auto-renew today.** In **admin.microsoft.com** → Billing → Your products → the subscription, set *Recurring billing* to **Off**. The trial keeps running for 30 days.
3. **Add a second user.** Users → Active users → **Add a user** → `colleague@…`, with a license. Also confirm your own account has a license.
4. **Provision mailboxes and Teams.** Sign in to **outlook.office.com** and **teams.microsoft.com** as **both** users (use two browser profiles). Exchange them one email and one Teams chat.
5. **Allow custom apps** in **admin.teams.microsoft.com**:
   - Teams apps → Manage apps → *Actions* → **Org-wide app settings** → custom apps **On**.
   - Teams apps → **Setup policies → Global** → **Upload custom apps = On** → Save.
6. **Entra app "SignalHub"** (used by Outlook Mail, Outlook Calendar and Teams chats). In **entra.microsoft.com** → App registrations → **New registration**:
   - Accounts: *Any organizational directory and personal Microsoft accounts*.
   - Redirect URI: **Web**, `$API/oauth/callback/microsoft`.
   - Copy **Application (client) ID** → `MS_CLIENT_ID`.
   - Certificates & secrets → **New client secret**. Copy the **Value** → `MS_CLIENT_SECRET`.
   - API permissions → Microsoft Graph → **Delegated**: `openid profile email offline_access User.Read Mail.Read Calendars.Read Calendars.ReadWrite Chat.Read`.
     `Calendars.ReadWrite` is only asked for when a person creates an event.
   - Click **Grant admin consent for <tenant>**; all rows should show green ticks.

## 3. Google Cloud + Firebase
1. **Project.** Create the project, link billing, and add a **$10 budget alert** (Billing → Budgets & alerts).
2. **Run the bootstrap script.** It enables APIs and creates Firestore (us-central1), KMS, Pub/Sub, the service accounts, IAM bindings and secret placeholders:
   ```bash
   PROJECT_ID=$PROJECT_ID ./infra/bootstrap.sh
   ```
3. **Firebase** (console.firebase.google.com):
   - **Add project** → pick the **same** GCP project.
   - Authentication → Get started → enable **Email/Password**.
   - Project settings → Your apps → **Web app**. Copy the config into `mobile/.env`: `EXPO_PUBLIC_FIREBASE_API_KEY`, `_AUTH_DOMAIN`, `_PROJECT_ID`, `_APP_ID`.

## 4. Slack
1. Create a free workspace at slack.com/get-started, with a `#demo` channel and a second account.
2. At **api.slack.com/apps** → Create New App → *From scratch* → "SignalHub" → your workspace.
3. Basic Information → copy **Client ID**, **Client Secret** and **Signing Secret** into `backend/.env`.
4. **OAuth & Permissions:**
   - Redirect URL: `$API/oauth/callback/slack`.
   - **User Token Scopes:** `channels:history groups:history im:history mpim:history users:read channels:read groups:read im:read mpim:read`.
5. **Event Subscriptions:** do this *after* the first deploy (step 7).
   - Turn it on and set the Request URL to `$API/webhooks/slack`. It should show *Verified*.
   - Under **Subscribe to events on behalf of users**, add `message.channels message.groups message.im message.mpim`, then Save.

## 5. Google Calendar and Gmail OAuth (same GCP project)
1. Go to **console.cloud.google.com/auth**:
   - Get started → app name *SignalHub* → Audience **External**.
   - Keep the app in **Testing** and add your Google account under **Test users**.
2. **Data access:** add the scopes `openid`, `email`, `https://www.googleapis.com/auth/calendar.readonly`,
   `https://www.googleapis.com/auth/calendar.events.owned` (only asked for when a person creates an event) and
   `https://www.googleapis.com/auth/gmail.readonly`.
3. **Clients** → Create client → **Web application**:
   - Redirect URI: `$API/oauth/callback/google`.
   - Copy the Client ID and secret **immediately** → `GOOGLE_OAUTH_CLIENT_ID` / `_SECRET`.
4. On the consent screen, users will see "Google hasn't verified this app" → **Continue**. In Testing mode
   tokens expire after 7 days. **Audience → Publish app** ends that: no review is needed for up to 100 people, who still see the warning.

## 6. Apple (iCloud Mail + Siri)
- **App-specific password.** Your Apple ID needs 2FA. Go to **account.apple.com** → Sign-In and Security → **App-Specific Passwords** → **Generate an app-specific password** → "SignalHub". You enter it later in the app's Apple Mail form only.
- **iPhone:** Siri on and the Shortcuts app present. For the Siri setup, see [siri-shortcut.md](siri-shortcut.md).

## 7. Configure, deploy, wire
```bash
cp backend/.env.example backend/.env     # fill in GCP_PROJECT_ID + the values collected above
PROJECT_ID=$PROJECT_ID ./infra/push-secrets.sh
PROJECT_ID=$PROJECT_ID ./infra/deploy.sh      # builds with Cloud Build, deploys api + worker, prints API_URL
PROJECT_ID=$PROJECT_ID ./infra/wire.sh        # Pub/Sub push + Scheduler jobs -> private worker
curl $API/health                             # {"ok":true,...}
```
Then finish Slack **Event Subscriptions** (step 4.5).

## 8. Web app (Teams tab) + Firestore rules
```bash
cp mobile/.env.example mobile/.env            # Firebase web config + EXPO_PUBLIC_API_BASE_URL=$API
cd mobile && npx expo export -p web && cd ..
npx firebase-tools deploy --only firestore --project $PROJECT_ID        # rules and indexes
uv run --project backend python infra/deploy_web.py                     # the website
```

## 9. Teams app package
Microsoft's command-line tool registers the app and the bot in one step. No Azure subscription is needed.
```bash
alias teams='npx -y @microsoft/teams.cli'
teams login --device-code       # sign in with the Microsoft 365 account
teams app create --name SignalHub --endpoint $API/api/messages --teams-managed --sign-in-audience myOrg \
  --color-icon teams/color.png --outline-icon teams/outline.png --env .env.teams --json
```
1. Copy the three values from `.env.teams` (git-ignored) into `backend/.env` as `TEAMS_BOT_CLIENT_ID`, `TEAMS_BOT_CLIENT_SECRET` and
   `TEAMS_BOT_TENANT_ID`, then delete the file.
2. Put the `teamsAppId` from the answer into `teams/app-id.txt`.
3. Upload our own description, tab and commands, and give the server the keys:
   ```bash
   ./teams/build.sh
   teams app manifest upload teams/build/manifest.json $(cat teams/app-id.txt)
   ./infra/push-secrets.sh && ./infra/deploy.sh
   ```
4. Open the link from `teams app get $(cat teams/app-id.txt) --install-link` and press **Add**.

`teams app doctor $(cat teams/app-id.txt)` checks the registration when something does not work. Without the tool, upload
`teams/build/signalhub-teams.zip` in Teams → **Apps** → *Manage your apps* → **Upload an app**, and create the bot in the
[Teams Developer Portal](https://dev.teams.microsoft.com) → Tools → **Bot management**.

In the **SignalHub** tab, log in and connect one Microsoft signal. The bot answers only people it knows this way. Then
send it `status`.

## 10. Phones
- **iPhone:** open the website in Safari, tap Share, then **Add to Home Screen**. It opens full screen with its own icon.
- **Android** (also captures calls and voice notes). Google Cloud builds the app, no Android tools are needed:
  ```bash
  gcloud builds submit mobile --config infra/android-build.yaml --project $PROJECT_ID
  mkdir -p mobile/release && gcloud storage cp gs://${PROJECT_ID}_cloudbuild/apk/signalhub.apk mobile/release/
  uv run --project backend python infra/deploy_web.py      # publishes it as /download/signalhub.apk
  ```
  On the phone: Settings on the website → **Get the Android app**, allow the installation, then
  Signals → Google Android → **Allow and connect**.

## 11. Glean / MCP
In the app, go to Settings → **Create a key**. Then follow [../glean/README.md](../glean/README.md).

## Pre-demo checklist
See [demo-script.md](demo-script.md). Run `MIN_INSTANCES=1 PROJECT_ID=$PROJECT_ID ./infra/deploy.sh` on demo day.
