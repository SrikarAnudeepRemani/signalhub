"""Pipeline, OAuth state, polling jobs and pure helpers."""

from datetime import timedelta
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from app.connectors.apple_mail import new_uids
from app.connectors.msgraph import MICROSOFT
from app.connectors.oauth import consume_state, start_oauth
from app.connectors.registry import get_connector
from app.core.errors import AppError
from app.core.models import Kind
from app.core.services import pipeline
from app.core.util import parse_iso, strip_html, utcnow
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


async def test_poll_job_runs_teams_sync(ctx, mock_http):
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


async def test_revoked_token_marks_connection_error(ctx, mock_http):
    await seed_connection("u1", "teams", cursor={"since": utcnow().isoformat()})
    mock_http.get("https://graph.microsoft.com/v1.0/me/chats").mock(return_value=httpx.Response(401))
    await pipeline.process_event({"type": "poll", "uid": "u1", "signal": "teams"})
    conn = await ctx.store.get_connection("u1", "teams")
    assert conn["status"] == "error" and "Reconnect required" in conn["lastError"]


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
