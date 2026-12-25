"""Creating events: into the person's own calendar, only with their permission, and never twice. No real invitation is
sent: Google's and Microsoft's answers are recorded ones."""

import json
from datetime import timedelta

import httpx
import pytest

from app.core.context import get_ctx
from app.core.errors import AppError
from app.core.services import connections, events
from app.core.services.tokens import create_token
from app.core.util import to_iso, utcnow
from tests.conftest import auth
from tests.helpers import items_for, seed_connection
from tests.test_mcp import _call

GCAL = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
READ = "https://www.googleapis.com/auth/calendar.readonly"
CREATE = "https://www.googleapis.com/auth/calendar.events.owned"
GRAPH = "https://graph.microsoft.com/v1.0"
MEET, TEAMS = "https://meet.google.com/abc-defg-hij", "https://teams.microsoft.com/l/meetup-join/1"

FORM = {  # 15:00 in Chicago, where January is 6 hours behind UTC
    "title": " Project sync ", "start": "2099-01-15T21:00:00Z", "end": "2099-01-15T21:30:00Z", "timeZone": "America/Chicago",
    "guests": ["priya@example.com", "Priya@example.com", " "], "location": "Room 4", "notes": "Agenda", "video": True,
    "clientId": "form-1",
}
PLAIN = {k: v for k, v in FORM.items() if k not in ("guests", "location", "notes", "video")}


async def _calendar(signal: str, can_create=True, status="connected", **secret):
    await seed_connection("u1", signal, **secret)
    await get_ctx().store.put_connection("u1", signal, {"canCreate": can_create, "status": status})


def _google_answer(request):
    sent = json.loads(request.content)
    return httpx.Response(200, json={
        **{k: sent[k] for k in ("id", "summary", "start", "end")}, "status": "confirmed", "updated": to_iso(utcnow()),
        "htmlLink": "https://calendar.google.com/e", **({"hangoutLink": MEET} if "conferenceData" in sent else {})})


def _outlook_answer(request):
    sent = json.loads(request.content)
    return httpx.Response(201, json={
        "id": "AAMk1", "subject": sent["subject"], "webLink": "https://outlook.office.com/e",
        "start": {"dateTime": "2099-01-15T21:00:00.0000000", "timeZone": "UTC"},
        "end": {"dateTime": "2099-01-15T21:30:00.0000000", "timeZone": "UTC"},
        **({"onlineMeeting": {"joinUrl": TEAMS}} if sent.get("isOnlineMeeting") else {})})


async def _sign_in(client, mock_http, allowed: str, create=False):
    """Google's sign-in page, where the person ticks `allowed`. Returns what SignalHub asked for."""
    mock_http.post("https://oauth2.googleapis.com/token").respond(json={
        "access_token": "at", "refresh_token": "rt", "expires_in": 3600, "scope": f"openid {allowed}"})
    mock_http.get(GCAL).respond(json={"items": [], "nextSyncToken": "S1"})
    mock_http.post(f"{GCAL}/watch").respond(json={"resourceId": "r1"})
    r = await client.post("/v1/connections/google_calendar/connect", headers=auth("u1"), json={"create": create})
    asked = httpx.URL(r.json()["authUrl"]).params
    done = await client.get("/oauth/callback/google", params={"code": "c", "state": asked["state"]})
    assert done.status_code == 200, done.text
    return asked["scope"].split()


async def _can_create() -> bool:
    return bool((await get_ctx().store.get_connection("u1", "google_calendar")).get("canCreate"))


# ---- the two calendars -----------------------------------------------------------------------------
async def test_an_event_goes_to_google_and_comes_back_once(client, ctx, mock_http):
    await _calendar("google_calendar", cursor={"syncToken": "S1"})
    insert = mock_http.post(GCAL).mock(side_effect=_google_answer)
    mock_http.get(GCAL).mock(side_effect=lambda _: httpx.Response(200, json={
        "items": [_google_answer(insert.calls.last.request).json()], "nextSyncToken": "S2"}))

    r = await client.post("/v1/events", headers=auth("u1"), json=FORM)
    assert r.status_code == 201, r.text
    assert {k: r.json()[k] for k in ("signal", "title", "start", "joinUrl")} == {
        "signal": "google_calendar", "title": "Project sync", "start": "2099-01-15T21:00:00.000Z", "joinUrl": MEET}
    sent = json.loads(insert.calls.last.request.content)
    assert dict(insert.calls.last.request.url.params) == {"sendUpdates": "all", "conferenceDataVersion": "1"}
    assert sent["start"] == {"dateTime": "2099-01-15T21:00:00.000Z", "timeZone": "America/Chicago"}
    assert sent["attendees"] == [{"email": "Priya@example.com"}]  # once, however it is written
    assert (sent["location"], sent["description"]) == ("Room 4", "Agenda")
    assert sent["conferenceData"]["createRequest"]["conferenceSolutionKey"] == {"type": "hangoutsMeet"}

    assert [i["title"] for i in await items_for("u1")] == ["Project sync"]  # captured without waiting for Google's call
    conn = await ctx.store.get_connection("u1", "google_calendar")
    assert [e["title"] for e in conn["upcoming"]] == ["Project sync"]
    log = json.dumps(ctx.store.audit, default=str)
    assert "create_event" in log and "Project" not in log and "example.com" not in log


async def test_an_event_goes_to_outlook(client, mock_http):
    await _calendar("outlook_calendar")
    mock_http.get(f"{GRAPH}/me/calendar").respond(json={"defaultOnlineMeetingProvider": "teamsForBusiness"})
    insert = mock_http.post(f"{GRAPH}/me/events").mock(side_effect=_outlook_answer)
    r = await client.post("/v1/events", headers=auth("u1"), json=FORM)
    assert r.status_code == 201, r.text
    assert (r.json()["start"], r.json()["joinUrl"]) == ("2099-01-15T21:00:00.000Z", TEAMS)
    sent = json.loads(insert.calls.last.request.content)
    assert sent["start"] == {"dateTime": "2099-01-15T15:00:00", "timeZone": "America/Chicago"}
    assert sent["attendees"] == [{"emailAddress": {"address": "Priya@example.com"}, "type": "required"}]
    assert (sent["isOnlineMeeting"], sent["onlineMeetingProvider"]) == (True, "teamsForBusiness")
    assert (sent["location"], sent["body"]["content"]) == ({"displayName": "Room 4"}, "Agenda")


async def test_outlook_gets_utc_when_it_does_not_know_the_time_zone(client, mock_http):
    await _calendar("outlook_calendar")
    insert = mock_http.post(f"{GRAPH}/me/events").mock(side_effect=lambda request: (
        _outlook_answer(request) if b'"UTC"' in request.content
        else httpx.Response(400, json={"error": {"message": "TimeZoneNotSupportedException"}})))
    assert (await client.post("/v1/events", headers=auth("u1"), json=PLAIN)).status_code == 201
    first, second = (json.loads(c.request.content) for c in insert.calls)
    assert second["start"] == {"dateTime": "2099-01-15T21:00:00", "timeZone": "UTC"}
    assert first["transactionId"] == second["transactionId"]


async def test_an_outlook_account_without_video_calls_says_so(client, mock_http):
    await _calendar("outlook_calendar")
    mock_http.get(f"{GRAPH}/me/calendar").respond(json={"defaultOnlineMeetingProvider": "unknown"})
    insert = mock_http.post(f"{GRAPH}/me/events").mock(side_effect=_outlook_answer)
    r = await client.post("/v1/events", headers=auth("u1"), json=FORM)
    assert r.status_code == 400 and "video call" in r.json()["error"]["message"] and not insert.called


# ---- the permission --------------------------------------------------------------------------------
async def test_the_permission_is_asked_for_only_when_it_is_needed(client, mock_http):
    insert = mock_http.post(GCAL).mock(side_effect=_google_answer)
    assert CREATE not in await _sign_in(client, mock_http, READ)
    r = await client.post("/v1/events", headers=auth("u1"), json=PLAIN)
    assert r.status_code == 403 and r.json()["error"]["code"] == "permission_needed" and not insert.called

    assert {READ, CREATE} <= set(await _sign_in(client, mock_http, READ, create=True))  # the second box is not ticked
    assert not await _can_create()
    await _sign_in(client, mock_http, f"{READ} {CREATE}", create=True)
    assert await _can_create()
    assert (await client.post("/v1/events", headers=auth("u1"), json=PLAIN)).status_code == 201


async def test_signing_in_again_keeps_the_permission_and_disconnecting_ends_it(client, mock_http):
    mock_http.post("https://oauth2.googleapis.com/revoke").respond(200)
    await _sign_in(client, mock_http, f"{READ} {CREATE}", create=True)
    assert CREATE in await _sign_in(client, mock_http, f"{READ} {CREATE}")
    assert await _can_create()
    await connections.disconnect("u1", "google_calendar")
    assert not await _can_create()
    assert CREATE not in await _sign_in(client, mock_http, f"{READ} {CREATE}")  # Google also returns earlier permissions
    assert not await _can_create()


async def test_microsoft_names_permissions_in_two_ways(ctx):
    from app.connectors.registry import get_connector

    for scope, allowed in (("Calendars.ReadWrite User.Read", True), ("https://graph.microsoft.com/calendars.readwrite", True),
                           ("Calendars.Read User.Read", False), (None, False)):
        rec = await seed_connection("u1", "outlook_calendar", credentials={"access_token": "at", "scope": scope})
        assert get_connector("outlook_calendar").can_create(rec) is allowed


async def test_only_calendars_can_ask_for_it(client):
    r = await client.post("/v1/connections/slack/connect", headers=auth("u1"), json={"create": True})
    assert r.status_code == 400 and "Slack" in r.json()["error"]["message"]


# ---- which calendar --------------------------------------------------------------------------------
async def test_which_calendar_is_used(ctx):
    async def reason(signal=None):
        with pytest.raises(AppError) as e:
            await events.choose_calendar("u1", signal)
        return e.value.code

    assert await reason() == "not_connected" == await reason("outlook_calendar")
    assert await reason("outlook_mail") == "not_a_calendar"
    await _calendar("google_calendar", can_create=False, status="error")
    assert await reason() == "sign_in_again" == await reason("google_calendar")
    await _calendar("google_calendar", can_create=False)
    assert (await events.choose_calendar("u1"))["signal"] == "google_calendar"
    await _calendar("outlook_calendar")
    assert (await events.choose_calendar("u1"))["signal"] == "outlook_calendar"  # the only one that is allowed to
    await _calendar("google_calendar")
    assert await reason() == "which_calendar"


# ---- the form --------------------------------------------------------------------------------------
@pytest.mark.parametrize(("change", "code"), [
    ({"title": "  "}, "no_title"),
    ({"title": "x" * 251}, "too_long"),
    ({"notes": "x" * 8001}, "too_long"),
    ({"end": "2099-01-15T21:00:00Z"}, "bad_times"),
    ({"start": "2020-01-15T21:00:00Z", "end": "2020-01-15T22:00:00Z"}, "in_the_past"),
    ({"timeZone": "Mars/Base"}, "bad_time_zone"),
    ({"timeZone": "../../etc/passwd"}, "bad_time_zone"),
    ({"guests": ["priya"]}, "bad_guest"),
    ({"guests": ["a@b.co, c@d.co"]}, "bad_guest"),
    ({"guests": [f"g{n}@example.com" for n in range(21)]}, "too_many_guests"),
])
async def test_mistakes_are_explained_before_anything_is_sent(client, mock_http, change, code):
    await _calendar("google_calendar")
    insert = mock_http.post(GCAL).mock(side_effect=_google_answer)
    r = await client.post("/v1/events", headers=auth("u1"), json={**FORM, **change})
    assert (r.status_code, r.json()["error"]["code"]) == (400, code) and not insert.called


async def test_a_time_without_a_zone_is_refused(client):
    await _calendar("google_calendar")
    assert (await client.post("/v1/events", headers=auth("u1"), json={**PLAIN, "start": "2099-01-15T15:00"})).status_code == 422


async def test_the_same_form_sent_twice_is_one_event(client, mock_http):
    await _calendar("google_calendar")
    known = {}

    def insert(request):
        sent = json.loads(request.content)
        if sent["id"] in known:
            return httpx.Response(409, json={"error": {"message": "The requested identifier already exists."}})
        known[sent["id"]] = _google_answer(request)
        return known[sent["id"]]

    mock_http.post(GCAL).mock(side_effect=insert)
    mock_http.get(url__regex=rf"{GCAL}/\w+").mock(side_effect=lambda r: known[r.url.path.split("/")[-1]])
    mock_http.get(GCAL).respond(json={"items": [], "nextSyncToken": "S2"})
    first, second = [(await client.post("/v1/events", headers=auth("u1"), json=PLAIN)).json() for _ in range(2)]
    assert first == second and len(known) == 1
    changed = await client.post("/v1/events", headers=auth("u1"), json={**PLAIN, "title": "Another one"})
    assert changed.json()["title"] == "Another one" and len(known) == 2
    assert all(set(id_) <= set("0123456789abcdef") for id_ in known)  # Google allows only a few characters


# ---- when the provider says no ---------------------------------------------------------------------
@pytest.mark.parametrize(("answer", "status", "code", "after"), [
    (httpx.Response(401), 409, "sign_in_again", "error"),
    (httpx.Response(403, json={"error": {"message": "Calendar usage limits exceeded."}}), 400, "refused", "connected"),
    (httpx.Response(503), 503, "try_again", "connected"),
    (httpx.ReadTimeout("slow"), 503, "try_again", "connected"),
])
async def test_a_refusal_is_explained(client, ctx, mock_http, answer, status, code, after):
    await _calendar("google_calendar")
    mock_http.post(GCAL).mock(side_effect=[answer])
    r = await client.post("/v1/events", headers=auth("u1"), json=PLAIN)
    assert (r.status_code, r.json()["error"]["code"]) == (status, code)
    assert (await ctx.store.get_connection("u1", "google_calendar"))["status"] == after
    if code == "refused":
        assert "usage limits" in r.json()["error"]["message"]


async def test_an_event_counts_as_created_when_only_the_sync_fails(client, mock_http):
    await _calendar("google_calendar", cursor={"syncToken": "S1"})
    mock_http.post(GCAL).mock(side_effect=_google_answer)
    mock_http.get(GCAL).respond(503)
    assert (await client.post("/v1/events", headers=auth("u1"), json=PLAIN)).status_code == 201


async def test_a_new_access_key_does_not_move_the_position_back(ctx, mock_http):
    """The server and the worker both renew sign-ins. The server's copy of the position may be old by then."""
    from app.connectors.google import GOOGLE
    from app.connectors.oauth import access_token

    old = await seed_connection("u1", "google_calendar", cursor={"syncToken": "OLD"}, credentials={
        "access_token": "at", "refresh_token": "rt", "expires_at": (utcnow() - timedelta(hours=1)).timestamp()})
    await ctx.store.update_secret("u1", "google_calendar", {"cursor": {"syncToken": "NEW"}})
    mock_http.post("https://oauth2.googleapis.com/token").respond(json={"access_token": "at2", "expires_in": 3600})
    assert await access_token(ctx, GOOGLE, old) == "at2"
    now = await ctx.vault.load("u1", "google_calendar")
    assert now.cursor == {"syncToken": "NEW"} and now.credentials["access_token"] == "at2"


# ---- who may do it ---------------------------------------------------------------------------------
async def test_keys_cannot_invite_people(client, mock_http):
    await _calendar("google_calendar")
    insert = mock_http.post(GCAL).mock(side_effect=_google_answer)
    device, _ = await create_token("u1", "device", "phone", signal="siri")
    r = await client.post("/v1/events", headers={"Authorization": f"Bearer {device}"}, json=PLAIN)
    assert r.status_code == 403
    key, _ = await create_token("u1", "pat", "assistant")
    r = await client.post("/v1/events", headers={"Authorization": f"Bearer {key}"}, json=FORM)
    assert (r.status_code, r.json()["error"]["code"]) == (403, "guests_need_app") and not insert.called


async def test_an_assistant_creates_events_without_guests(ctx, mock_http):
    from app.api.main import create_api_app

    app = create_api_app()
    async with app.router.lifespan_context(app):
        token, _ = await create_token("u1", "pat", "pytest")
        insert = mock_http.post(GCAL).mock(side_effect=_google_answer)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://api.test") as client:
            async def ask(**changes):
                args = {"title": "Focus", "start": "2099-01-15T15:00", "timezone": "America/Chicago", **changes}
                result = (await _call(client, token, "tools/call", {"name": "create_event", "arguments": args}))["result"]
                text = result["content"][0]["text"]
                return text if result.get("isError") else json.loads(text)

            tool = next(t for t in (await _call(client, token, "tools/list"))["result"]["tools"] if t["name"] == "create_event")
            assert not [name for name in tool["inputSchema"]["properties"] if "guest" in name or "attend" in name]
            assert tool["annotations"]["readOnlyHint"] is False and "Outlook Calendar" in tool["description"]

            assert "No calendar is connected" in await ask()
            await _calendar("google_calendar", can_create=False)
            link = await ask()
            assert link["action"] == "open_link" and CREATE in httpx.URL(link["url"]).params["scope"] and not insert.called

            await _calendar("google_calendar")
            made = await ask(guests=["stranger@example.com"], minutes=45)  # an invented field changes nothing
            assert (made["start"], made["end"]) == ("2099-01-15T21:00:00.000Z", "2099-01-15T21:45:00.000Z")
            sent = insert.calls.last.request.content
            assert json.loads(sent)["attendees"] == [] and b"stranger" not in sent
            for wrong in ({"start": "2099-01-15"}, {"start": "tomorrow"}, {"timezone": "Mars/Base"}):
                assert "2026-12-28T15:00" in await ask(**wrong)
            night = await ask(start="2099-03-08T01:00", minutes=150)  # the clocks change at 02:00 that night
            assert (night["start"], night["end"]) == ("2099-03-08T07:00:00.000Z", "2099-03-08T09:30:00.000Z")
