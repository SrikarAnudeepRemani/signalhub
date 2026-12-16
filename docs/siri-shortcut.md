# Siri signal: the "Capture to SignalHub" Apple Shortcut

Apple doesn't expose Siri history to third-party apps. SignalHub captures what you *tell Siri* instead, with a Shortcut that Siri runs by voice. It works on an iPhone, an iPad or a Mac.

## 1. Get your token
In SignalHub, go to **Signals → Apple Siri → Connect** and copy the token (`shp_dev_…`). It is shown only once.

## 2. Build the Shortcut (about 1 minute, iPhone or Mac)
1. Open **Shortcuts**, tap **+** (New Shortcut) and name it **Capture to SignalHub**.
2. Add the action **Dictate Text** (Stop Listening: After Pause).
3. Add the action **Get Contents of URL**:
   - **URL:** `https://<API_URL>/v1/ingest/device`
   - **Method:** `POST`
   - **Headers:**
     - `Authorization` = `Bearer <your token>`
     - `Content-Type` = `application/json`
   - **Request Body:** `JSON`, with these fields:
     - `signal` (Text) = `siri`
     - `kind` (Text) = `voice_note`
     - `text` (Text) = *Dictated Text* (the variable from step 2)
     - `device` (Text) = `iPhone`
4. *(Optional)* Add **Speak Text** with "Captured".
5. Say **"Hey Siri, Capture to SignalHub"**, then speak your note. It appears in the Feed in about 1 second.
   On a Mac, you can also click **▶** on the shortcut in the Shortcuts app.

## 3. (Optional) Share it with other users
Share → **Copy iCloud Link**. Set the token as an **Import Question** so each user pastes their own token. Put the link in `SIRI_SHORTCUT_URL` in `backend/.env` and redeploy; the app then shows a **Get the shortcut** button.

## Test without a phone
```bash
curl -X POST "$API/v1/ingest/device" -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"signal":"siri","kind":"voice_note","text":"Test note from curl","device":"Mac"}'
```

**Upgrade path:** a native **App Intent** inside the iOS app (zero setup for users). It needs a paid Apple Developer account and an Xcode build.
