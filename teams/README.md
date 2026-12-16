# SignalHub inside Microsoft Teams

The Teams app has two parts:
- **The SignalHub tab:** the same Expo screens as the mobile app (web build on Firebase Hosting, entry `/teams`).
- **The SignalHub bot:** the Teams SDK for Python, running inside the API at `/api/messages`.

Teams users get everything without installing the mobile app:
- register and log in;
- connect and disconnect signals (provider sign-in opens in a Teams popup);
- see the live status board and feed;
- use chat commands;
- receive proactive "new item captured" notifications.

## Build and install
1. Register the bot. See [docs/setup.md §2.7](../docs/setup.md); it gives you `TEAMS_BOT_CLIENT_ID` / `TEAMS_BOT_CLIENT_SECRET` / `TEAMS_BOT_TENANT_ID`.
2. Put the values in `backend/.env`, then run `./infra/push-secrets.sh` and `./infra/deploy.sh`.
3. Build the package with `./teams/build.sh`. It produces `teams/build/signalhub-teams.zip`:
   - The manifest includes the tab, the bot, `validDomains` and the privacy and terms URLs.
   - With no bot ID yet, the script builds a tab-only package.
4. In Teams → **Apps** → *Manage your apps* → **Upload an app** → *Upload a custom app* → select the zip. Custom app uploads must be enabled in the Teams admin center.

## Bot commands
`help` · `today` · `status` · `recent [signal]` · `search <words>` · `connect <signal>` · `disconnect <signal>` · `notify on|off`

The bot finds your SignalHub account by your Teams **work email**, so register in the app or tab with that same email.

## Stretch: single sign-on in the tab
On the Entra app:
1. *Expose an API* → set `api://<WEB_HOST>/<MS_CLIENT_ID>`.
2. Add the scope `access_as_user`.
3. Pre-authorize the Teams clients `1fec8e78-bce4-4aaf-ab1b-5451cc387264` and `5e3ce6c0-2b1f-4285-8d4b-75ee78787346`.
4. Add `webApplicationInfo` to the manifest.

The tab would then call `authentication.getAuthToken()` and swap the token for a Firebase custom token.
