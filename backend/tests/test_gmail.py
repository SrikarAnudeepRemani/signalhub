"""Gmail: Google sign-in, notifications through Pub/Sub, received and sent email. Google's answers are recorded ones."""

import base64
import json
import time
from datetime import timedelta

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from app.connectors import gmail
from app.core.models import Mode
from app.core.services import connections, pipeline
from app.core.util import strip_html, utcnow
from tests.helpers import items_for, seed_connection

API = "https://gmail.googleapis.com/gmail/v1/users/me"
REVOKE = "https://oauth2.googleapis.com/revoke"
READ = "https://www.googleapis.com/auth/gmail.readonly"
INVOKER = "signalhub-invoker@proj.iam.gserviceaccount.com"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
CURSOR = {"historyId": "100", "mailbox": "me@gmail.com"}
EVENT = {"type": "webhook", "uid": "u1", "signal": "gmail"}


def _b64(text: str) -> str:
    return base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")


def _mail(id_: str, labels: list[str], subject="Hello", text="Hi there", at=None, sender="Priya <priya@example.com>"):
    return {
        "id": id_, "threadId": f"t-{id_}", "labelIds": labels, "snippet": "snippet",
        "internalDate": str(int((at or utcnow()).timestamp() * 1000)),
        "payload": {
            "mimeType": "multipart/alternative",
            "headers": [{"name": "Subject", "value": subject}, {"name": "From", "value": sender},
                        {"name": "To", "value": "Sam <sam@example.com>, lee@example.com"}],
            "parts": [{"mimeType": "text/plain", "body": {"data": _b64(text)}},
                      {"mimeType": "text/html", "body": {"data": _b64(f"<p>{text}</p>")}}],
        },
    }


def _mailbox(mock_http, *mails, history_id="200"):
    """Gmail with these emails, all of them new since the saved position."""
    mock_http.get(f"{API}/profile").respond(json={"emailAddress": "Me@gmail.com", "historyId": history_id})
    mock_http.get(f"{API}/messages").respond(json={"messages": [{"id": m["id"]} for m in mails]})
    for m in mails:
        mock_http.get(f"{API}/messages/{m['id']}").respond(json=m)
    return mock_http.get(f"{API}/history").respond(json={"historyId": history_id, "history": [
        {"messagesAdded": [{"message": {"id": m["id"], "labelIds": m["labelIds"]}}]} for m in mails]})


@pytest.fixture
def cloud(ctx, monkeypatch):
    monkeypatch.setattr(ctx.settings, "gcp_project_id", "proj")


async def _sign_in(client, mock_http, scope: str):
    who = jwt.encode({"sub": "g-1", "email": "me@gmail.com"}, "k" * 32, algorithm="HS256")
    mock_http.post("https://oauth2.googleapis.com/token").respond(json={
        "access_token": "at", "refresh_token": "rt", "expires_in": 3600, "scope": scope, "id_token": who})
    start = await connections.begin_connect("u1", "gmail")
    asked = httpx.URL(start.auth_url).params
    assert READ in asked["scope"]
    return await client.get("/oauth/callback/google", params={"code": "c", "state": asked["state"]})


async def test_connect_subscribes_and_shows_recent_email(client, ctx, mock_http, cloud):
    _mailbox(mock_http, _mail("m1", ["INBOX"]))
    watch = mock_http.post(f"{API}/watch").respond(json={"historyId": "200", "expiration": "1900000000000"})
    assert (await _sign_in(client, mock_http, f"openid {READ}")).status_code == 200
    asked = json.loads(watch.calls.last.request.content)
    assert asked["topicName"] == "projects/proj/topics/gmail-push" and asked["labelIds"] == ["INBOX", "SENT"]
    status = await connections.get_status("u1", "gmail")
    assert (status["status"], status["mode"], status["accountLabel"]) == ("connected", Mode.PUSH, "me@gmail.com")
    assert "gmail:me@gmail.com:u1" in ctx.store.routes
    assert (await items_for("u1", "gmail"))[0]["backfill"] is True
    assert (await ctx.vault.load("u1", "gmail")).cursor == {"historyId": "200", "mailbox": "me@gmail.com"}


async def test_without_the_gmail_box_it_is_not_connected(client, ctx, mock_http):
    r = await _sign_in(client, mock_http, "openid")
    assert r.status_code == 400 and "Gmail access was not allowed" in r.text
    assert await ctx.store.get_secret("u1", "gmail") is None


async def test_checks_every_minute_when_google_refuses_notifications(client, ctx, mock_http, cloud):
    _mailbox(mock_http)
    mock_http.post(f"{API}/watch").respond(403, json={"error": {"message": "no permission on the topic"}})
    assert (await _sign_in(client, mock_http, f"openid {READ}")).status_code == 200
    status = await connections.get_status("u1", "gmail")
    assert (status["status"], status["mode"]) == ("connected", "poll") and "every minute" in status["notice"]


async def test_captures_received_and_sent_but_no_drafts_or_spam(ctx, mock_http):
    await seed_connection("u1", "gmail", cursor=CURSOR)
    _mailbox(mock_http, _mail("in", ["INBOX", "UNREAD"], "Invoice"), _mail("out", ["SENT"], "Re: Invoice", "Paid"),
             _mail("draft", ["DRAFT"]), _mail("spam", ["SPAM"]), _mail("archived", ["CATEGORY_UPDATES"]))
    await pipeline.process_event(EVENT)
    await pipeline.process_event(EVENT)  # Google may notify twice
    rows = {r["title"]: r for r in await items_for("u1", "gmail")}
    assert set(rows) == {"Invoice", "Re: Invoice"} and len(await items_for("u1", "gmail")) == 2
    assert rows["Invoice"]["body"] == "Hi there" and rows["Invoice"]["metadata"]["direction"] == "received"
    assert rows["Invoice"]["actor"] == {"name": "Priya", "address": "priya@example.com"}
    assert rows["Re: Invoice"]["body"] == "To: Sam, lee@example.com\nPaid"
    assert rows["Re: Invoice"]["metadata"]["direction"] == "sent"
    assert rows["Invoice"]["sourceUrl"] == "https://mail.google.com/mail/?authuser=me%40gmail.com#all/in"
    assert (await ctx.vault.load("u1", "gmail")).cursor["historyId"] == "200"


async def test_reads_all_pages_and_skips_an_email_deleted_meanwhile(ctx, mock_http):
    await seed_connection("u1", "gmail", cursor=CURSOR)
    _mailbox(mock_http, _mail("m1", ["INBOX"]))

    def page(request):
        first = "pageToken" not in request.url.params
        added = {"message": {"id": "gone" if first else "m1", "labelIds": ["INBOX"]}}
        return httpx.Response(200, json={"historyId": "300", "history": [{"messagesAdded": [added]}]}
                              | ({"nextPageToken": "p2"} if first else {}))

    mock_http.get(f"{API}/history").mock(side_effect=page)
    mock_http.get(f"{API}/messages/gone").respond(404)
    await pipeline.process_event(EVENT)
    assert len(await items_for("u1", "gmail")) == 1
    assert (await ctx.vault.load("u1", "gmail")).cursor["historyId"] == "300"


async def test_a_position_that_is_too_old_reads_only_email_since_connecting(ctx, mock_http):
    await seed_connection("u1", "gmail", cursor=CURSOR)
    _mailbox(mock_http, _mail("new", ["INBOX"], "New", at=utcnow() + timedelta(seconds=5)),
             _mail("old", ["INBOX"], "Old", at=utcnow() - timedelta(days=3)), history_id="900")
    mock_http.get(f"{API}/history").respond(404)
    await pipeline.process_event(EVENT)
    assert [r["title"] for r in await items_for("u1", "gmail")] == ["New"]
    assert (await ctx.vault.load("u1", "gmail")).cursor["historyId"] == "900"


async def test_the_daily_renewal_also_catches_up(ctx, mock_http, cloud):
    await seed_connection("u1", "gmail", cursor=CURSOR, subscription={"mailbox": "me@gmail.com"})
    await ctx.store.put_connection("u1", "gmail", {"subscriptionExpiresAt": utcnow()})
    _mailbox(mock_http, _mail("m1", ["INBOX"]))
    watch = mock_http.post(f"{API}/watch").respond(json={"historyId": "200"})
    assert await pipeline.run_renew_job() == 1
    assert watch.call_count == 1 and len(await items_for("u1", "gmail")) == 1
    assert await pipeline.run_renew_job() == 0  # not again before tomorrow


# ---- the webhook ------------------------------------------------------------------------------------
def _token(key=KEY, **changed) -> str:
    return jwt.encode({"iss": "https://accounts.google.com", "aud": "https://api.test/webhooks/gmail", "email": INVOKER,
                       "email_verified": True, "exp": int(time.time()) + 600, **changed}, key, algorithm="RS256")


async def _notify(client, token: str | None):
    data = base64.b64encode(json.dumps({"emailAddress": "me@gmail.com", "historyId": 200}).encode()).decode()
    return await client.post("/webhooks/gmail", json={"message": {"data": data}},
                             headers={"Authorization": f"Bearer {token}"} if token else {})


@pytest.fixture
def google_keys(cloud, monkeypatch):
    class Found:
        key = KEY.public_key()

    monkeypatch.setattr(gmail._google_keys, "get_signing_key_from_jwt", lambda token: Found)


async def test_a_notification_reaches_everyone_with_that_mailbox(client, ctx, mock_http, google_keys):
    for uid in ("u1", "u2"):
        await seed_connection(uid, "gmail", cursor=CURSOR)
        await ctx.store.put_route(f"gmail:me@gmail.com:{uid}", {"type": "gmail", "uid": uid, "signal": "gmail"})
    _mailbox(mock_http, _mail("m1", ["INBOX"]))
    assert (await _notify(client, _token())).status_code == 204
    assert len(await items_for("u1")) == len(await items_for("u2")) == 1


async def test_forged_notifications_are_refused(client, ctx, mock_http, google_keys):
    await seed_connection("u1", "gmail", cursor=CURSOR)
    await ctx.store.put_route("gmail:me@gmail.com:u1", {"type": "gmail", "uid": "u1", "signal": "gmail"})
    history = _mailbox(mock_http)
    stranger = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    for token in (None, "nonsense", _token(stranger), _token(aud="https://other.test"), _token(email="x@evil.test"),
                  _token(email_verified=False), _token(iss="https://evil.test"), _token(exp=1)):
        assert (await _notify(client, token)).status_code == 403
    assert history.call_count == 0


# ---- one Google permission for several signals ---------------------------------------------------------
async def _google_signals(ctx, gmail_account, calendar_account):
    soon = (utcnow() + timedelta(hours=1)).timestamp()
    for signal, account in (("gmail", gmail_account), ("google_calendar", calendar_account)):
        await seed_connection("u1", signal, credentials={"access_token": "at", "expires_at": soon, "account": account})


async def test_disconnecting_one_google_signal_keeps_the_other(ctx, mock_http):
    revoke = mock_http.post(REVOKE).respond(200)
    await _google_signals(ctx, "g-1", "g-1")
    await connections.disconnect("u1", "google_calendar")
    assert revoke.call_count == 0  # it would have ended Gmail too
    await connections.disconnect("u1", "gmail")
    assert revoke.call_count == 1


async def test_another_google_account_does_not_keep_the_access(ctx, mock_http):
    revoke = mock_http.post(REVOKE).respond(200)
    await _google_signals(ctx, "g-1", "g-2")
    await connections.disconnect("u1", "google_calendar")
    assert revoke.call_count == 1


async def test_disconnecting_stops_the_mailbox_only_for_the_last_person(ctx, mock_http):
    mock_http.post(REVOKE).respond(200)
    stop = mock_http.post(f"{API}/stop").respond(204)
    for uid in ("u1", "u2"):
        await seed_connection(uid, "gmail", cursor=CURSOR, subscription={"mailbox": "me@gmail.com"})
        await ctx.store.put_route(f"gmail:me@gmail.com:{uid}", {"type": "gmail", "uid": uid, "signal": "gmail"})
    await connections.disconnect("u1", "gmail")
    assert stop.call_count == 0
    await connections.disconnect("u2", "gmail")
    assert stop.call_count == 1 and not ctx.store.routes


def test_styles_are_not_text():
    assert strip_html("<head><style>p{color:red}</style></head><header>Hi</header><p>there</p>") == "Hithere"
