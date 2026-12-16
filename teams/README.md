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
All steps are in [docs/setup.md, section 9](../docs/setup.md#9-teams-app-package). In short: Microsoft's command-line tool
registers the app and the bot, and `./teams/build.sh` makes the description from `manifest.template.json`:
- The addresses and the bot id come from `backend/.env`, the names of the signals from the app's signal list.
- `app-id.txt` belongs to one installation, so it is not in git. The script makes one when it is missing.
- With no bot id yet, it builds a package with the tab only.

## Bot commands
`help` · `today` · `status` · `recent [signal]` · `search <words>` · `connect <signal>` · `disconnect <signal>` · `notify on|off`

The bot finds your SignalHub account by your Teams **work email**. It answers only when that account has a Microsoft signal
connected with the same Microsoft account. Sign-up does not check email addresses, so the address alone proves nothing.

## Stretch: single sign-on in the tab
On the Entra app:
1. *Expose an API* → set `api://<WEB_HOST>/<MS_CLIENT_ID>`.
2. Add the scope `access_as_user`.
3. Pre-authorize the Teams clients `1fec8e78-bce4-4aaf-ab1b-5451cc387264` and `5e3ce6c0-2b1f-4285-8d4b-75ee78787346`.
4. Add `webApplicationInfo` to the manifest.

The tab would then call `authentication.getAuthToken()` and swap the token for a Firebase custom token.
