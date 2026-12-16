"""Failed or partial connections must be explained clearly and never reported as connected."""

import httpx
import pytest
from imap_tools import MailboxLoginError

from app.connectors import apple_mail
from app.core.errors import AppError
from app.core.services import connections
from app.core.signals import SignalId
from app.core.util import provider_error
from tests.conftest import auth

CAL = "https://www.googleapis.com/auth/calendar.readonly"


async def _google_callback(client, ctx, mock_http, scope: str):
    mock_http.post("https://oauth2.googleapis.com/token").mock(return_value=httpx.Response(200, json={
        "access_token": "at", "refresh_token": "rt", "expires_in": 3600, "scope": scope}))
    start = await connections.begin_connect("u1", SignalId.GOOGLE_CALENDAR)
    return await client.get("/oauth/callback/google", params={"code": "c", "state": httpx.URL(start.auth_url).params["state"]})


async def test_google_without_calendar_box_is_not_connected(client, ctx, mock_http):
    r = await _google_callback(client, ctx, mock_http, "openid https://www.googleapis.com/auth/userinfo.email")
    assert r.status_code == 400 and "tick" in r.text
    st = await connections.get_status("u1", SignalId.GOOGLE_CALENDAR)
    assert st["status"] == "disconnected" and "not allowed" in st["lastError"]
    assert await ctx.store.get_secret("u1", "google_calendar") is None


async def test_google_with_calendar_box_connects(client, ctx, mock_http):
    mock_http.get("https://www.googleapis.com/calendar/v3/calendars/primary/events").mock(
        return_value=httpx.Response(200, json={"items": [], "nextSyncToken": "S1"}))
    mock_http.post("https://www.googleapis.com/calendar/v3/calendars/primary/events/watch").mock(
        return_value=httpx.Response(200, json={"resourceId": "r1", "expiration": "1900000000000"}))
    r = await _google_callback(client, ctx, mock_http, f"openid {CAL}")
    assert r.status_code == 200
    assert (await connections.get_status("u1", SignalId.GOOGLE_CALENDAR))["status"] == "connected"


async def test_apple_mail_rejects_other_mailboxes_before_contacting_apple(ctx, monkeypatch):
    monkeypatch.setattr(apple_mail, "_imap_status", lambda creds: pytest.fail("must not send this login to Apple"))
    with pytest.raises(AppError) as e:
        await connections.complete_form("u1", SignalId.APPLE_MAIL, {"email": "me@corp.onmicrosoft.com", "appPassword": "x"})
    assert "@icloud.com" in e.value.message


@pytest.mark.parametrize(("password", "hint"), [("MyApplePassw0rd", "not an app-specific"), ("abcd-efgh-ijkl-mnop", "check the email")])
async def test_apple_mail_login_hints(ctx, monkeypatch, password, hint):
    def reject(creds):
        raise MailboxLoginError(("NO", [b"AUTHENTICATIONFAILED"]), "OK")

    monkeypatch.setattr(apple_mail, "_imap_status", reject)
    with pytest.raises(AppError) as e:
        await connections.complete_form("u1", SignalId.APPLE_MAIL, {"email": "me@icloud.com", "appPassword": password})
    assert hint in e.value.message


async def test_opening_a_form_does_not_show_connecting(client):
    await client.post("/v1/connections/apple_mail/connect", json={}, headers=auth())
    r = await client.get("/v1/signals", headers=auth())
    assert next(s for s in r.json()["signals"] if s["signal"] == "apple_mail")["status"] == "disconnected"


def test_provider_error_is_readable():
    assert provider_error(403, '{"error": {"code": 403, "message": "Insufficient Permission"}}') == "Insufficient Permission"
    assert provider_error(400, '{"error": "invalid_grant"}') == "invalid_grant"
    assert provider_error(502, "") == "HTTP 502" and provider_error(400, "<html>") == "<html>"
