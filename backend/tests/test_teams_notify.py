"""The bot's message about captured items: two plain requests, so that the worker never loads the Teams SDK."""

import json
import os
import subprocess
import sys

import pytest

from app.api import teams_notify
from app.connectors.registry import get_connector
from app.core.models import Kind
from app.core.services.fanout import fanout
from app.core.util import utcnow

TOKEN = "https://login.microsoftonline.com/t1/oauth2/v2.0/token"
SEND = "https://smba.test/amer/t1/v3/conversations/a:1/activities"


def item(uid: str, backfill: bool = False):
    return get_connector("slack").item(
        uid, kind=Kind.MESSAGE, external_id="1", title="#demo", body="Deck is\nready", occurred_at=utcnow(), backfill=backfill
    )


@pytest.fixture
async def bot(ctx, mock_http, monkeypatch):
    for name, value in {"client_id": "bot-app", "client_secret": "bot-secret", "tenant_id": "t1"}.items():
        monkeypatch.setattr(ctx.settings, f"teams_bot_{name}", value)
    monkeypatch.setattr(teams_notify, "_token", ("", 0.0))
    monkeypatch.setattr(teams_notify, "_last_sent", {})
    for uid in ("u1", "u2"):
        await ctx.store.put_teams_ref(uid, {"conversationId": "a:1", "serviceUrl": "https://smba.test/amer/t1/", "notify": True})
    token = mock_http.post(TOKEN).respond(json={"access_token": "bot-token", "expires_in": 3599})
    return token, mock_http.post(SEND).respond(201, json={"id": "1"})


async def test_new_items_are_announced_with_one_sign_in(ctx, bot):
    token, send = bot
    for uid in ("u1", "u2"):
        await fanout(ctx, uid, [item(uid)])
    assert token.call_count == 1 and send.call_count == 2
    request = send.calls.last.request
    message = json.loads(request.content)
    assert request.headers["authorization"] == "Bearer bot-token"
    assert message["type"] == "message" and message["conversation"] == {"id": "a:1"}
    assert "1 new item captured" in message["text"] and "**#demo** — Deck is ready _(Slack)_" in message["text"]


async def test_history_bursts_and_switched_off_messages_stay_quiet(ctx, bot):
    _, send = bot
    await fanout(ctx, "u1", [item("u1", backfill=True)])
    assert send.call_count == 0
    await fanout(ctx, "u1", [item("u1")])
    await fanout(ctx, "u1", [item("u1")])  # a moment later
    assert send.call_count == 1
    await ctx.store.put_teams_ref("u2", {"notify": False})
    await fanout(ctx, "u2", [item("u2")])
    assert send.call_count == 1


async def test_a_message_that_fails_never_stops_capturing(ctx, bot):
    _, send = bot
    send.respond(403, json={"error": {"code": "BotNotInConversationRoster"}})
    await fanout(ctx, "u1", [item("u1")])
    assert send.call_count == 1


def test_the_worker_starts_without_the_teams_sdk():
    """Loading it takes many seconds in the cloud, and everything else the worker has to do would wait."""
    code = "import sys, app.main, app.api.teams_notify; print([m for m in sys.modules if m.startswith('microsoft_teams')])"
    out = subprocess.run([sys.executable, "-c", code], env={**os.environ, "ROLE": "worker"}, capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "[]"
