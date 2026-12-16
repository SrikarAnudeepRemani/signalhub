"""Pipeline, OAuth state, polling jobs and pure helpers."""

import re
from contextlib import nullcontext
from datetime import timedelta
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from app.connectors import apple_mail
from app.connectors.apple_mail import new_uids
from app.connectors.msgraph import MICROSOFT
from app.connectors.oauth import consume_state, start_oauth
from app.connectors.registry import get_connector
from app.core.errors import AppError, TransientError
from app.core.models import Kind
from app.core.services import pipeline
from app.core.util import parse_iso, strip_html, utcnow
from tests.conftest import auth
from tests.helpers import items_for, seed_connection


async def test_save_items_is_idempotent(ctx):
    item = get_connector("slack").item("u1", kind=Kind.MESSAGE, external_id="T:C:1", title="hi", occurred_at=utcnow())
    assert len(await pipeline.save_items(ctx, "u1", [item, item])) == 1
    assert await pipeline.save_items(ctx, "u1", [item]) == []


async def test_old_items_are_marked_backfill(ctx):
    old = get_connector("outlook_mail").item("u1", kind=Kind.EMAIL, external_id="x", title="old",
                                              occurred_at=utcnow() - timedelta(days=2))
    assert old.backfill is True and old.latency_ms is None


async def test_oauth_state_is_signed_and_single_use(ctx):
    url = await start_oauth(ctx, MICROSOFT, uid="u1", signal="outlook_mail", scopes=["Mail.Read"], return_to=None)
    q = parse_qs(urlparse(url).query)
    assert q["code_challenge_method"] == ["S256"] and q["redirect_uri"] == ["https://api.test/oauth/callback/microsoft"]
    state = q["state"][0]
    rec = await consume_state(ctx, state)
    assert rec["uid"] == "u1" and rec["verifier"]
    with pytest.raises(AppError):
        await consume_state(ctx, state)  # replay
    with pytest.raises(AppError):
        await consume_state(ctx, state[:-2] + "xx")  # tampered


async def test_poll_job_runs_teams_sync(ctx, mock_http, monkeypatch):
    """Teams normally uses push; this is the fallback when Microsoft refuses the subscription."""
    since = utcnow() - timedelta(minutes=1)
    await seed_connection("u1", "teams", cursor={"since": since.isoformat()}, mode="poll")
    await ctx.store.put_connection("u1", "teams", {"nextPollAt": utcnow() - timedelta(seconds=1)})
    now = utcnow().isoformat().replace("+00:00", "Z")
    mock_http.get("https://graph.microsoft.com/v1.0/me/chats").mock(return_value=httpx.Response(200, json={"value": [
        {"id": "19:abc", "chatType": "oneOnOne", "webUrl": "https://teams/chat",
         "lastMessagePreview": {"createdDateTime": now}},
        {"id": "19:old", "chatType": "group", "lastMessagePreview": {"createdDateTime": "2020-01-01T00:00:00Z"}},
    ]}))
    mock_http.get("https://graph.microsoft.com/v1.0/chats/19:abc/messages").mock(return_value=httpx.Response(200, json={
        "value": [
            {"id": "2", "messageType": "message", "createdDateTime": now,
             "from": {"user": {"displayName": "Colleague"}}, "body": {"content": "<p>Can you review <b>the deck</b>?</p>"}},
            {"id": "1", "messageType": "systemEventMessage", "createdDateTime": now},
        ]}))
    assert await pipeline.run_poll_job() == 1
    rows = await items_for("u1", "teams")
    assert len(rows) == 1 and rows[0]["body"] == "Can you review the deck?"
    conn = await ctx.store.get_connection("u1", "teams")
    assert conn["itemCount"] == 1 and conn["nextPollAt"] > utcnow()
    assert await pipeline.run_poll_job() == 0  # not due again yet
    this_one_was_late = utcnow() + timedelta(seconds=45)
    monkeypatch.setattr(pipeline, "utcnow", lambda: this_one_was_late)
    assert await pipeline.run_poll_job() == 1  # so the next one, on time, comes after less than a minute


async def test_revoked_token_marks_connection_error(ctx, mock_http):
    await seed_connection("u1", "teams", cursor={"since": utcnow().isoformat()})
    mock_http.get("https://graph.microsoft.com/v1.0/me/chats").mock(return_value=httpx.Response(401))
    await pipeline.process_event({"type": "poll", "uid": "u1", "signal": "teams"})
    conn = await ctx.store.get_connection("u1", "teams")
    assert conn["status"] == "error" and "Reconnect required" in conn["lastError"]


@pytest.mark.parametrize("answer", [
    httpx.Response(429), httpx.Response(403, text="<html>"), httpx.Response(503),
    httpx.Response(400, json={"error": "temporarily_unavailable"}), httpx.Response(200, json={}),
])
async def test_a_busy_sign_in_server_does_not_end_the_connection(ctx, mock_http, answer):
    await seed_connection("u1", "google_calendar", credentials={"access_token": "old", "refresh_token": "rt", "expires_at": 1.0})
    mock_http.post("https://oauth2.googleapis.com/token").mock(return_value=answer)
    with pytest.raises(TransientError):  # Pub/Sub delivers the event again
        await pipeline.process_event({"type": "poll", "uid": "u1", "signal": "google_calendar"})
    assert (await ctx.store.get_connection("u1", "google_calendar"))["status"] == "connected"
    assert (await ctx.vault.load("u1", "google_calendar")).credentials["refresh_token"] == "rt"


async def test_an_item_is_not_lost_when_saving_it_fails(ctx, mock_http, monkeypatch):
    await seed_connection("u1", "google_calendar", cursor={"syncToken": "S1"})
    mock_http.get("https://www.googleapis.com/calendar/v3/calendars/primary/events").mock(
        return_value=httpx.Response(200, json={"items": [{"id": "e1", "summary": "Review"}], "nextSyncToken": "S2"}))
    event = {"type": "webhook", "uid": "u1", "signal": "google_calendar"}

    async def busy(*_, **__):
        raise RuntimeError("database is busy")

    with monkeypatch.context() as m:
        m.setattr(ctx.store, "save_item", busy)
        with pytest.raises(RuntimeError):
            await pipeline.process_event(event)
    assert (await ctx.vault.load("u1", "google_calendar")).cursor["syncToken"] == "S1"  # so the next try finds it again
    await pipeline.process_event(event)
    assert [i["title"] for i in await items_for("u1")] == ["Review"]
    assert (await ctx.vault.load("u1", "google_calendar")).cursor["syncToken"] == "S2"


async def test_a_note_that_is_delivered_twice_is_saved_once(client, ctx):
    key = (await client.post("/v1/connections/siri/connect", json={}, headers=auth())).json()["device"]["token"]
    sent = await client.post("/v1/ingest/device", json={"text": "Call Priya"}, headers={"Authorization": f"Bearer {key}"})
    assert sent.status_code == 202
    await pipeline.process_event(ctx.bus.published[-1])
    assert len(await items_for("u1", "siri")) == 1


async def test_a_burst_of_mail_is_captured_completely(ctx, monkeypatch):
    """60 new emails between two checks: 25 per check, the oldest first."""
    def mail(uid):
        return SimpleNamespace(uid=uid, subject=f"Mail {uid}", from_values=None, from_="", headers={}, date=utcnow(), text="t", html="")

    box = SimpleNamespace(
        folder=SimpleNamespace(status=lambda *_: {"UIDVALIDITY": 1, "UIDNEXT": 161}),
        uids=lambda _: range(101, 161), fetch=lambda which, **_: [mail(int(u)) for u in re.findall(r"\d+", str(which))],
    )
    monkeypatch.setattr(apple_mail, "_open", lambda creds: nullcontext(box))
    await seed_connection("u1", "apple_mail", cursor={"uidValidity": 1, "lastUid": 100})
    seen = []
    for _ in range(3):
        await pipeline.process_event({"type": "poll", "uid": "u1", "signal": "apple_mail"})
        seen.append((len(await items_for("u1")), (await ctx.vault.load("u1", "apple_mail")).cursor["lastUid"]))
    assert seen == [(25, 125), (50, 150), (60, 160)]


async def test_events_for_disconnected_signal_are_dropped(ctx):
    await pipeline.process_event({"type": "poll", "uid": "nobody", "signal": "slack"})  # no exception


def test_new_uids_filters_imap_star_quirk():
    assert new_uids([5, 6, 7], 6) == [7]
    assert new_uids([7], 7) == []  # "8:*" returns 7 when nothing is new


def test_parse_iso_handles_graph_formats():
    assert parse_iso("2026-12-14T10:00:00.1234567Z").microsecond == 123456
    assert parse_iso("2026-12-14T10:00:00").tzinfo is not None
    assert parse_iso(None) is None


def test_strip_html():
    assert strip_html("<p>Hello&nbsp;<b>world</b></p>") == "Hello\xa0world"
