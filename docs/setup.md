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
| Teams bot endpoint | `$API/api/messages` |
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
   - API permissions → Microsoft Graph → **Delegated**: `openid profile email offline_access User.Read Mail.Read Calendars.Read Chat.Read`.
   - Click **Grant admin consent for <tenant>**; all rows should show green ticks.
7. **Teams bot.** In **dev.teams.microsoft.com** → Tools → **Bot management** → **New bot** "SignalHub Bot":
   - Endpoint address: `$API/api/messages`.
   - Client secrets → **Add**. Copy it → `TEAMS_BOT_CLIENT_SECRET`.
   - Bot ID → `TEAMS_BOT_CLIENT_ID`. Your tenant ID (Entra → Overview) → `TEAMS_BOT_TENANT_ID`.
   - If the portal refuses: create an **Azure Bot** (Single Tenant, F0, free) in the Azure portal and enable the *Microsoft Teams* channel.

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

## 5. Google Calendar OAuth (same GCP project)
1. Go to **console.cloud.google.com/auth**:
   - Get started → app name *SignalHub* → Audience **External**.
   - Keep the app in **Testing** and add your Google account under **Test users**.
2. **Data access:** add the scopes `openid`, `email` and `https://www.googleapis.com/auth/calendar.readonly`.
3. **Clients** → Create client → **Web application**:
   - Redirect URI: `$API/oauth/callback/google`.
   - Copy the Client ID and secret **immediately** → `GOOGLE_OAUTH_CLIENT_ID` / `_SECRET`.
4. On the consent screen, users will see "Google hasn't verified this app" → **Continue**. In Testing mode tokens expire after 7 days, so reconnect before the demo.

## 6. Apple (iCloud Mail + Siri)
- **App-specific password.** Your Apple ID needs 2FA. Go to **account.apple.com** → Sign-In and Security → **App-Specific Passwords** → `+` "SignalHub". You enter it later in the app's Apple Mail form only.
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
```bash
./teams/build.sh        # -> teams/build/signalhub-teams.zip
```
In Teams → **Apps** → *Manage your apps* → **Upload an app** → *Upload a custom app*, then select the zip. Open the **SignalHub** tab, or chat with the bot and send `status`.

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
