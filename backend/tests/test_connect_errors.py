"""Failed or partial connections must be explained clearly and never reported as connected."""

import ssl

import httpx
import pytest
from imap_tools import MailboxLoginError

from app.connectors import apple_mail
from app.core.errors import AppError
from app.core.services import connections, users
from app.core.util import provider_error
from tests.conftest import auth
from tests.helpers import seed_connection

CAL = "https://www.googleapis.com/auth/calendar.readonly"


async def _google_callback(client, ctx, mock_http, scope: str):
    mock_http.post("https://oauth2.googleapis.com/token").mock(return_value=httpx.Response(200, json={
        "access_token": "at", "refresh_token": "rt", "expires_in": 3600, "scope": scope}))
    start = await connections.begin_connect("u1", "google_calendar")
    return await client.get("/oauth/callback/google", params={"code": "c", "state": httpx.URL(start.auth_url).params["state"]})


async def test_google_without_calendar_box_is_not_connected(client, ctx, mock_http):
    r = await _google_callback(client, ctx, mock_http, "openid https://www.googleapis.com/auth/userinfo.email")
    assert r.status_code == 400 and "tick" in r.text
    st = await connections.get_status("u1", "google_calendar")
    assert st["status"] == "disconnected" and "not allowed" in st["lastError"]
    assert await ctx.store.get_secret("u1", "google_calendar") is None


async def test_google_with_calendar_box_connects(client, ctx, mock_http):
    mock_http.get("https://www.googleapis.com/calendar/v3/calendars/primary/events").mock(
        return_value=httpx.Response(200, json={"items": [], "nextSyncToken": "S1"}))
    mock_http.post("https://www.googleapis.com/calendar/v3/calendars/primary/events/watch").mock(
        return_value=httpx.Response(200, json={"resourceId": "r1", "expiration": "1900000000000"}))
    r = await _google_callback(client, ctx, mock_http, f"openid {CAL}")
    assert r.status_code == 200
    assert (await connections.get_status("u1", "google_calendar"))["status"] == "connected"


async def test_an_unfinished_sign_in_does_not_stop_a_working_signal(client, ctx, mock_http):
    async def state_now():
        rec = await ctx.vault.load("u1", "google_calendar")
        return (await connections.get_status("u1", "google_calendar"))["status"], rec.cursor

    working = ("connected", {"syncToken": "S1"})
    await seed_connection("u1", "google_calendar", cursor={"syncToken": "S1"})
    start = await connections.begin_connect("u1", "google_calendar")
    assert await state_now() == working  # the window is open, or was closed
    state = httpx.URL(start.auth_url).params["state"]
    assert (await client.get("/oauth/callback/google", params={"error": "access_denied", "state": state})).status_code == 400
    assert await state_now() == working  # cancelled
    assert (await _google_callback(client, ctx, mock_http, "openid")).status_code == 400
    assert await state_now() == working  # finished without the permission we need


async def test_connecting_again_ends_the_old_subscription(client, ctx, mock_http):
    api = "https://www.googleapis.com/calendar/v3"
    await seed_connection("u1", "google_calendar", subscription={"channelId": "old", "resourceId": "r0"})
    await ctx.store.put_route("gcal:old", {"type": "gcal", "uid": "u1", "signal": "google_calendar"})
    mock_http.get(f"{api}/calendars/primary/events").mock(return_value=httpx.Response(200, json={"nextSyncToken": "S1"}))
    mock_http.post(f"{api}/calendars/primary/events/watch").mock(return_value=httpx.Response(200, json={"resourceId": "r1"}))
    stop = mock_http.post(f"{api}/channels/stop").mock(return_value=httpx.Response(204))
    assert (await _google_callback(client, ctx, mock_http, f"openid {CAL}")).status_code == 200
    assert stop.call_count == 1 and len(ctx.store.routes) == 1 and "gcal:old" not in ctx.store.routes


async def test_deleting_an_account_leaves_no_sign_in_keys(ctx):
    uid = (await users.register("me@contoso.com", "long-enough")).uid
    await seed_connection(uid, "apple_mail", credentials={"password": "secret"})
    await ctx.store.put_connection(uid, "apple_mail", {"status": "disconnected"})  # e.g. a cancelled sign-in, before the fix
    await users.delete_account(uid)
    assert not ctx.store.secrets and not ctx.store.connections


def test_the_mail_server_has_to_prove_who_it_is(monkeypatch):
    seen = {}

    class Box:
        def __init__(self, host, port, timeout, ssl_context):
            seen["tls"] = ssl_context

        def login(self, *_):
            return self

    monkeypatch.setattr("imap_tools.MailBox", Box)
    apple_mail._open({"host": "imap.test", "email": "me@imap.test", "password": "x"})
    assert seen["tls"].verify_mode == ssl.CERT_REQUIRED and seen["tls"].check_hostname


async def test_a_wrong_certificate_is_explained(ctx, monkeypatch):
    def refuse(creds):
        raise ssl.SSLCertVerificationError("self-signed certificate")

    monkeypatch.setattr(apple_mail, "_is_public", lambda host: True)
    monkeypatch.setattr(apple_mail, "_imap_status", refuse)
    with pytest.raises(AppError) as e:
        await connections.complete_form("u1", "apple_mail", {"email": "me@corp.com", "host": "mail.corp.com", "appPassword": "x"})
    assert e.value.code == "bad_certificate" and "was not sent" in e.value.message


async def test_apple_mail_rejects_other_mailboxes_before_contacting_apple(ctx, monkeypatch):
    monkeypatch.setattr(apple_mail, "_imap_status", lambda creds: pytest.fail("must not send this login to Apple"))
    with pytest.raises(AppError) as e:
        await connections.complete_form("u1", "apple_mail", {"email": "me@corp.onmicrosoft.com", "appPassword": "x"})
    assert "@icloud.com" in e.value.message


@pytest.mark.parametrize(("email", "host", "password", "hint"), [
    ("me@icloud.com", None, "MyApplePassw0rd", "not an app-specific"),
    ("me@icloud.com", None, "abcd-efgh-ijkl-mnop", "check the email"),
    ("me@gmail.com", "imap.gmail.com", "MyGooglePassw0rd", "myaccount.google.com/apppasswords"),
    ("me@gmail.com", "imap.gmail.com", "abcd efgh ijkl mnop", "check the email"),
])
async def test_mailbox_login_hints(ctx, monkeypatch, email, host, password, hint):
    seen = {}

    def reject(creds):
        seen.update(creds)
        raise MailboxLoginError(("NO", [b"AUTHENTICATIONFAILED"]), "OK")

    monkeypatch.setattr(apple_mail, "_is_public", lambda host: True)
    monkeypatch.setattr(apple_mail, "_imap_status", reject)
    with pytest.raises(AppError) as e:
        await connections.complete_form("u1", "apple_mail", {"email": email, "host": host, "appPassword": password})
    assert hint in e.value.message
    assert " " not in seen["password"]


@pytest.mark.parametrize("address", ["127.0.0.1", "10.0.0.5", "169.254.169.254", "::1", "fd00::1"])
async def test_mailbox_host_must_be_public(ctx, monkeypatch, address):
    monkeypatch.setattr(apple_mail, "_imap_status", lambda creds: pytest.fail("must not connect to a private address"))
    monkeypatch.setattr(apple_mail.socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", (address, 993))])
    with pytest.raises(AppError) as e:
        await connections.complete_form("u1", "apple_mail", {"email": "me@corp.com", "host": "mail.corp.com", "appPassword": "x"})
    assert e.value.code == "bad_host"


async def test_a_new_siri_key_switches_the_old_one_off(client):
    async def new_key():
        return (await client.post("/v1/connections/siri/connect", json={}, headers=auth())).json()["device"]["token"]

    async def send(key):
        r = await client.post("/v1/ingest/device", json={"signal": "siri", "text": "hi"}, headers={"Authorization": f"Bearer {key}"})
        return r.status_code

    old, new = await new_key(), await new_key()
    assert (await send(old), await send(new)) == (401, 202)


async def test_opening_a_form_does_not_show_connecting(client):
    await client.post("/v1/connections/apple_mail/connect", json={}, headers=auth())
    r = await client.get("/v1/signals", headers=auth())
    assert next(s for s in r.json()["signals"] if s["signal"] == "apple_mail")["status"] == "disconnected"


def test_provider_error_is_readable():
    assert provider_error(403, '{"error": {"code": 403, "message": "Insufficient Permission"}}') == "Insufficient Permission"
    assert provider_error(400, '{"error": "invalid_grant"}') == "invalid_grant"
    assert provider_error(502, "") == "HTTP 502" and provider_error(400, "<html>") == "<html>"
