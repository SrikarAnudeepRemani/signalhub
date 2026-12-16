"""Teams chats: one push subscription per user, exact message fetch, safety nets, and no loop with our own bot."""

import json
from datetime import timedelta

import httpx
import pytest

from app.core.services import pipeline
from app.core.signals import SignalId
from app.core.util import to_iso, utcnow
from tests.helpers import items_for, seed_connection

GRAPH = "https://graph.microsoft.com/v1.0"
CHAT = "19:aaa_bbb@unq.gbl.spaces"


def _credentials():
    return {"access_token": "at", "expires_at": (utcnow() + timedelta(hours=1)).timestamp(), "ms_user_id": "me-id"}


def _message(id_: str, text: str, **extra):
    return {"id": id_, "messageType": "message", "createdDateTime": to_iso(utcnow()),
            "from": {"user": {"displayName": "Colleague"}}, "body": {"content": f"<p>{text}</p>"}, **extra}


def _notification(*message_ids: str, chat: str = CHAT):
    return {"value": [{"subscriptionId": "sub-t", "clientState": "cs", "changeType": "created",
                       "resource": f"chats('{chat}')/messages('{m}')"} for m in message_ids]}


@pytest.fixture
async def teams(ctx):
    await seed_connection("u1", SignalId.TEAMS, credentials=_credentials(), cursor={"since": to_iso(utcnow())},
                          subscription={"id": "sub-t", "clientState": "cs"})
    await ctx.store.put_route("graph:sub-t", {"type": "graph", "uid": "u1", "signal": "teams", "clientState": "cs"})


async def test_connect_subscribes_to_every_chat_of_the_user(ctx, mock_http):
    await seed_connection("u1", SignalId.TEAMS, credentials=_credentials())
    mock_http.get(f"{GRAPH}/me/chats").mock(return_value=httpx.Response(200, json={"value": []}))
    sub = mock_http.post(f"{GRAPH}/subscriptions").mock(return_value=httpx.Response(
        201, json={"id": "sub-1", "expirationDateTime": to_iso(utcnow() + timedelta(days=2))}))
    await pipeline.process_event({"type": "connected", "uid": "u1", "signal": "teams"})
    body = json.loads(sub.calls.last.request.content)
    assert body["resource"] == "/users/me-id/chats/getAllMessages" and body["changeType"] == "created"
    assert body["lifecycleNotificationUrl"]  # Microsoft requires it for subscriptions longer than one hour
    conn = await ctx.store.get_connection("u1", "teams")
    assert conn["mode"] == "push" and conn["subscriptionExpiresAt"] > utcnow()
    assert (await ctx.store.get_route("graph:sub-1"))["uid"] == "u1"


async def test_refused_subscription_falls_back_to_polling(ctx, mock_http):
    await seed_connection("u1", SignalId.TEAMS, credentials=_credentials())
    mock_http.get(f"{GRAPH}/me/chats").mock(return_value=httpx.Response(200, json={"value": []}))
    mock_http.post(f"{GRAPH}/subscriptions").mock(return_value=httpx.Response(403, json={"error": {"message": "Not allowed"}}))
    await pipeline.process_event({"type": "connected", "uid": "u1", "signal": "teams"})
    conn = await ctx.store.get_connection("u1", "teams")
    assert conn["status"] == "connected" and conn["mode"] == "poll" and "Not allowed" in conn["notice"]


async def test_notification_captures_exactly_the_new_messages(client, teams, mock_http):
    mock_http.get(f"{GRAPH}/chats/{CHAT}/messages/101").mock(return_value=httpx.Response(200, json=_message("101", "Can you <b>review</b>?")))
    mock_http.get(f"{GRAPH}/chats/{CHAT}/messages/102").mock(return_value=httpx.Response(200, json=_message("102", "Today please")))
    chat = mock_http.get(f"{GRAPH}/chats/{CHAT}").mock(return_value=httpx.Response(200, json={"id": CHAT, "chatType": "oneOnOne"}))
    for _ in range(2):  # Microsoft may deliver twice
        assert (await client.post("/webhooks/graph", json=_notification("101", "102"))).status_code == 202
    rows = await items_for("u1", "teams")
    assert sorted(r["body"] for r in rows) == ["Can you review?", "Today please"]
    assert rows[0]["title"] == "Chat · Colleague" and rows[0]["latencyMs"] is not None
    assert chat.call_count == 2  # once per notification, not once per message


async def test_message_not_readable_yet_is_found_by_the_catch_up(client, teams, mock_http):
    later = _message("103", "Hello", createdDateTime=to_iso(utcnow() + timedelta(seconds=1)))
    mock_http.get(f"{GRAPH}/chats/{CHAT}/messages/103").mock(return_value=httpx.Response(404))
    mock_http.get(f"{GRAPH}/me/chats").mock(return_value=httpx.Response(200, json={"value": [
        {"id": CHAT, "chatType": "oneOnOne", "lastMessagePreview": {"createdDateTime": later["createdDateTime"]}}]}))
    mock_http.get(f"{GRAPH}/chats/{CHAT}/messages").mock(return_value=httpx.Response(200, json={"value": [later]}))
    await client.post("/webhooks/graph", json=_notification("103"))
    assert [r["body"] for r in await items_for("u1", "teams")] == ["Hello"]


async def test_chat_with_our_own_bot_is_never_captured(client, ctx, teams, mock_http, monkeypatch):
    """The bot posts "new item captured" in Teams. Capturing that post would make it post again, forever."""
    monkeypatch.setattr(ctx.settings, "teams_bot_client_id", "bot-app-id")
    bot_chat = "19:me-id_bot-app-id@unq.gbl.spaces"
    await client.post("/webhooks/graph", json=_notification("1", chat=bot_chat))  # any request here would fail the mock
    mock_http.get(f"{GRAPH}/chats/{CHAT}/messages/2").mock(return_value=httpx.Response(200, json=_message(
        "2", "New item captured", **{"from": {"application": {"id": "bot-app-id", "displayName": "SignalHub"}}})))
    await client.post("/webhooks/graph", json=_notification("2"))
    assert await items_for("u1", "teams") == []


async def test_odd_resource_names_never_reach_a_url(client, teams, mock_http):
    chats = mock_http.get(f"{GRAPH}/me/chats").mock(return_value=httpx.Response(200, json={"value": []}))
    await client.post("/webhooks/graph", json=_notification("1", chat="x')/../../users/someone"))
    assert chats.call_count == 1 and await items_for("u1", "teams") == []  # plain catch-up instead


async def test_lost_subscription_is_recreated_and_caught_up(ctx, teams, mock_http):
    missed = _message("7", "Sent while the subscription was gone", createdDateTime=to_iso(utcnow() + timedelta(seconds=1)))
    mock_http.delete(f"{GRAPH}/subscriptions/sub-t").mock(return_value=httpx.Response(404))
    mock_http.post(f"{GRAPH}/subscriptions").mock(return_value=httpx.Response(
        201, json={"id": "sub-2", "expirationDateTime": to_iso(utcnow() + timedelta(days=2))}))
    mock_http.get(f"{GRAPH}/me/chats").mock(return_value=httpx.Response(200, json={"value": [
        {"id": CHAT, "chatType": "group", "topic": "Launch", "lastMessagePreview": {"createdDateTime": missed["createdDateTime"]}}]}))
    mock_http.get(f"{GRAPH}/chats/{CHAT}/messages").mock(return_value=httpx.Response(200, json={"value": [missed]}))
    await pipeline.process_event({"type": "renew", "uid": "u1", "signal": "teams", "payload": {"force": True}})
    assert (await ctx.store.get_secret("u1", "teams"))["subscription"]["id"] == "sub-2"
    assert [r["title"] for r in await items_for("u1", "teams")] == ["Launch"]


async def test_idle_check_writes_nothing(ctx, teams, mock_http, monkeypatch):
    mock_http.get(f"{GRAPH}/me/chats").mock(return_value=httpx.Response(200, json={"value": []}))
    event = {"type": "poll", "uid": "u1", "signal": "teams"}
    await pipeline.process_event(event)  # the first check stamps "last checked"
    writes = []
    for name in ("put_connection", "put_secret", "update_secret", "save_item"):
        original = getattr(ctx.store, name)

        async def spy(*a, _name=name, _original=original, **k):
            writes.append(_name)
            return await _original(*a, **k)

        monkeypatch.setattr(ctx.store, name, spy)
    await pipeline.process_event(event)
    assert writes == []
