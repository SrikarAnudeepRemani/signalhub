"""Webhook security + the doorbell/sync pattern for Slack, Microsoft Graph and Google Calendar."""

import hashlib
import hmac
import json
import time
from urllib.parse import parse_qs

import httpx

from app.core.services import connections
from tests.helpers import items_for, seed_connection

SIGNING_SECRET = "slack-signing-secret"


def slack_headers(body: bytes, secret: str = SIGNING_SECRET) -> dict[str, str]:
    ts = str(int(time.time()))
    sig = "v0=" + hmac.new(secret.encode(), f"v0:{ts}:".encode() + body, hashlib.sha256).hexdigest()
    return {"X-Slack-Request-Timestamp": ts, "X-Slack-Signature": sig, "Content-Type": "application/json"}


async def test_slack_url_verification_and_bad_signature(client):
    body = json.dumps({"type": "url_verification", "challenge": "xyz"}).encode()
    ok = await client.post("/webhooks/slack", content=body, headers=slack_headers(body))
    assert ok.json() == {"challenge": "xyz"}
    bad = await client.post("/webhooks/slack", content=body, headers=slack_headers(body, "wrong-secret"))
    assert bad.status_code == 401


async def test_slack_message_event_is_captured_once(client, ctx, mock_http):
    await seed_connection("u1", "slack", credentials={
        "access_token": "xoxp-1", "slack_user_id": "U1", "team_id": "T1", "team_url": "https://acme.slack.com/"})
    await ctx.store.put_route("slack:T1:U1", {"type": "slack", "uid": "u1", "signal": "slack"})
    mock_http.post("https://slack.com/api/users.info").mock(
        return_value=httpx.Response(200, json={"ok": True, "user": {"profile": {"display_name": "Priya"}}}))
    mock_http.post("https://slack.com/api/conversations.info").mock(
        return_value=httpx.Response(200, json={"ok": True, "channel": {"name": "launch"}}))
    event = {
        "type": "event_callback", "team_id": "T1", "event_id": "Ev1",
        "authorizations": [{"team_id": "T1", "user_id": "U1"}],
        "event": {"type": "message", "channel": "C1", "channel_type": "channel", "user": "U2",
                  "text": "Ship it <@U2> &amp; celebrate", "ts": f"{time.time():.6f}"},
    }
    body = json.dumps(event).encode()
    for _ in range(2):  # Slack retries -> still one item
        r = await client.post("/webhooks/slack", content=body, headers=slack_headers(body))
        assert r.status_code == 200
    rows = await items_for("u1", "slack")
    assert len(rows) == 1
    assert rows[0]["title"] == "#launch"
    assert rows[0]["body"] == "Ship it @Priya & celebrate"
    assert rows[0]["sourceUrl"].startswith("https://acme.slack.com/archives/C1/p")
    assert rows[0]["latencyMs"] < 60_000


async def _connect_slack(ctx, uid: str, person: str) -> None:
    await seed_connection(uid, "slack", credentials={"access_token": f"xoxp-{person}", "slack_user_id": person, "team_id": "T1"})
    await ctx.store.put_route(f"slack:T1:{person}:{uid}", {"type": "slack", "uid": uid, "signal": "slack"})


async def test_slack_message_reaches_everyone_in_the_conversation(client, ctx, mock_http):
    """Slack sends it once and names only U1. Here u3 is not in the chat, and u4 connected the same Slack account as u1."""
    for uid, person in {"u1": "U1", "u2": "U2", "u3": "U3", "u4": "U1", "u5": "U11"}.items():
        await _connect_slack(ctx, uid, person)

    def members(request):
        second = "cursor" in parse_qs(request.content.decode())
        return httpx.Response(200, json={"ok": True, "members": ["U2"] if second else ["U1"],
                                         "response_metadata": {"next_cursor": "" if second else "page2"}})

    def conversation(request):
        other = "U2" if request.headers["authorization"] == "Bearer xoxp-U1" else "U1"
        return httpx.Response(200, json={"ok": True, "channel": {"is_im": True, "user": other}})

    def person(request):
        name = {"U1": "Sam", "U2": "Priya"}[parse_qs(request.content.decode())["user"][0]]
        return httpx.Response(200, json={"ok": True, "user": {"profile": {"display_name": name}}})

    mock_http.post("https://slack.com/api/conversations.members").mock(side_effect=members)
    mock_http.post("https://slack.com/api/conversations.info").mock(side_effect=conversation)
    mock_http.post("https://slack.com/api/users.info").mock(side_effect=person)

    async def arrives(text: str, ts: float, **extra):
        body = json.dumps({
            "type": "event_callback", "team_id": "T1", "event_id": "Ev2", "authorizations": [{"team_id": "T1", "user_id": "U1"}],
            "event": {"type": "message", "channel": "D1", "channel_type": "im", "user": "U2", "text": text, "ts": f"{ts:.6f}", **extra},
        }).encode()
        for _ in range(2):  # Slack may send it again
            assert (await client.post("/webhooks/slack", content=body, headers=slack_headers(body))).status_code == 200

    await arrives("Lunch?", time.time())
    titles = {uid: [i["title"] for i in await items_for(uid)] for uid in ("u1", "u2", "u3", "u4", "u5")}
    assert titles == {"u1": ["DM with Priya"], "u2": ["DM with Sam"], "u3": [], "u4": ["DM with Priya"], "u5": []}
    await arrives("Only you can see this", time.time() + 1, is_ephemeral=True)
    assert [len(await items_for(uid)) for uid in ("u1", "u2", "u4")] == [2, 1, 1]


async def test_disconnecting_slack_leaves_other_users_of_that_account_alone(ctx, mock_http):
    revoke = mock_http.post("https://slack.com/api/auth.revoke").mock(return_value=httpx.Response(200, json={"ok": True}))
    for uid in ("u1", "u2"):
        await _connect_slack(ctx, uid, "U1")
    await connections.disconnect("u1", "slack")
    assert not revoke.called and list(ctx.store.routes) == ["slack:T1:U1:u2"]
    await connections.disconnect("u2", "slack")
    assert revoke.called and not ctx.store.routes


async def test_connecting_slack_again_replaces_the_old_route(client, ctx, mock_http):
    await ctx.store.put_route("slack:T1:U1", {"type": "slack", "uid": "u1", "signal": "slack"})  # an older key
    mock_http.post("https://slack.com/api/oauth.v2.access").mock(return_value=httpx.Response(200, json={
        "ok": True, "authed_user": {"id": "U7", "access_token": "xoxp-7"}, "team": {"id": "T1", "name": "Acme"}}))
    mock_http.post("https://slack.com/api/auth.test").mock(return_value=httpx.Response(200, json={"ok": True, "url": "https://a/"}))
    start = await connections.begin_connect("u1", "slack")
    state = httpx.URL(start.auth_url).params["state"]
    assert (await client.get("/oauth/callback/slack", params={"code": "c", "state": state})).status_code == 200
    assert list(ctx.store.routes) == ["slack:T1:U7:u1"]


async def test_graph_validation_handshake(client):
    r = await client.post("/webhooks/graph?validationToken=abc%20123")
    assert r.status_code == 200 and r.text == "abc 123" and r.headers["content-type"].startswith("text/plain")


async def test_graph_notification_triggers_delta_sync(client, ctx, mock_http):
    delta = "https://graph.microsoft.com/v1.0/me/mailFolders/inbox/messages/delta?$deltatoken=A"
    await seed_connection("u1", "outlook_mail", cursor={"deltaLink": delta},
                          subscription={"id": "sub1", "clientState": "cs"})
    await ctx.store.put_route("graph:sub1", {"type": "graph", "uid": "u1", "signal": "outlook_mail", "clientState": "cs"})
    mock_http.get(delta).mock(return_value=httpx.Response(200, json={
        "value": [{"id": "m1", "subject": "Budget approved", "bodyPreview": "Good news...",
                   "receivedDateTime": "2026-12-14T10:00:00Z",
                   "from": {"emailAddress": {"name": "CFO", "address": "cfo@contoso.com"}},
                   "webLink": "https://outlook.office.com/m1"}],
        "@odata.deltaLink": "https://graph.microsoft.com/v1.0/me/mailFolders/inbox/messages/delta?$deltatoken=B",
    }))
    # wrong clientState is ignored (spoofed notification)
    spoof = {"value": [{"subscriptionId": "sub1", "clientState": "evil", "changeType": "created"}]}
    assert (await client.post("/webhooks/graph", json=spoof)).status_code == 202
    assert await items_for("u1") == []
    good = {"value": [{"subscriptionId": "sub1", "clientState": "cs", "changeType": "created"}] * 3}
    assert (await client.post("/webhooks/graph", json=good)).status_code == 202
    rows = await items_for("u1", "outlook_mail")
    assert len(rows) == 1 and rows[0]["title"] == "Budget approved"
    assert rows[0]["actor"] == {"name": "CFO", "address": "cfo@contoso.com"}
    secret = await ctx.store.get_secret("u1", "outlook_mail")
    assert secret["cursor"]["deltaLink"].endswith("deltatoken=B")  # cursor advanced


async def test_google_calendar_push_triggers_sync(client, ctx, mock_http):
    await seed_connection("u1", "google_calendar", cursor={"syncToken": "S1"},
                          subscription={"channelId": "ch1", "token": "tok"})
    await ctx.store.put_route("gcal:ch1", {"type": "gcal", "uid": "u1", "signal": "google_calendar", "token": "tok"})
    mock_http.get("https://www.googleapis.com/calendar/v3/calendars/primary/events").mock(
        return_value=httpx.Response(200, json={
            "items": [{"id": "e1", "status": "confirmed", "summary": "Design review",
                       "updated": "2026-12-14T10:00:00Z", "htmlLink": "https://calendar.google.com/e1",
                       "start": {"dateTime": "2026-12-15T09:00:00Z"}, "end": {"dateTime": "2026-12-15T10:00:00Z"},
                       "organizer": {"email": "lead@example.com"}}],
            "nextSyncToken": "S2",
        }))
    headers = {"X-Goog-Channel-ID": "ch1", "X-Goog-Channel-Token": "tok", "X-Goog-Resource-State": "sync"}
    assert (await client.post("/webhooks/google-calendar", headers=headers)).status_code == 204
    assert await items_for("u1") == []  # 'sync' handshake does not trigger a sync
    headers["X-Goog-Resource-State"] = "exists"
    assert (await client.post("/webhooks/google-calendar", headers=headers)).status_code == 204
    rows = await items_for("u1", "google_calendar")
    assert rows[0]["title"] == "Design review" and rows[0]["kind"] == "event"
    assert (await ctx.store.get_secret("u1", "google_calendar"))["cursor"]["syncToken"] == "S2"
    bad = {**headers, "X-Goog-Channel-Token": "nope"}
    assert (await client.post("/webhooks/google-calendar", headers=bad)).status_code == 204
