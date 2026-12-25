# In simple words: Captures Slack messages. Slack sends us each new message, we check Slack's signature, put it
# in the queue and answer within 3 seconds. The message is already inside the event, so we do not have to fetch
# it.

"""Slack: Events API with user-scoped event subscriptions. The event itself carries the message,
so there is no cursor; idempotency comes from the deterministic id (team:channel:ts).

Slack sends a message once per workspace and names only one of the people who connected. The worker passes it on to
the others who are in that conversation.
"""

from __future__ import annotations

import json
import logging
import re
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from fastapi import APIRouter, Request
from slack_sdk.signature import SignatureVerifier

from app.connectors.http import ApiClient
from app.connectors.oauth import OAuthConnector, OAuthProvider
from app.core.context import get_ctx
from app.core.errors import AppError, ReauthRequired
from app.core.models import Actor, Kind, Mode
from app.core.signals import SignalInfo

if TYPE_CHECKING:
    from app.core.context import AppContext

log = logging.getLogger(__name__)
router = APIRouter()

SLACK = OAuthProvider(
    "slack",
    authorize_url="https://slack.com/oauth/v2/authorize",
    token_url="https://slack.com/api/oauth.v2.access",
    client_id_setting="slack_client_id",
    client_secret_setting="slack_client_secret",
    use_pkce=False, scope_param="user_scope", scope_sep=",",
)
_SKIP_SUBTYPES = {
    "message_changed", "message_deleted", "channel_join", "channel_leave", "channel_topic",
    "channel_purpose", "channel_name", "bot_add", "bot_remove", "group_join", "group_leave",
}
_USER_MENTION = re.compile(r"<@([UW][A-Z0-9]+)(?:\|[^>]*)?>")
_LINK = re.compile(r"<(https?://[^|>]+)\|([^>]+)>")
_BARE_LINK = re.compile(r"<(https?://[^>]+)>")
_CHANNEL = re.compile(r"<#C[A-Z0-9]+\|([^>]*)>")


async def _connected(ctx: AppContext, team: str | None, person: str = "") -> list[tuple[str, dict[str, Any]]]:
    """(Slack person, route) for everyone who connected this workspace, or only for one person in it.

    Keys are slack:{team}:{person}:{uid}, because two SignalHub users may connect the same Slack account.
    """
    rows = [(k.split(":")[2], route) for k, route in await ctx.store.routes_with_prefix(f"slack:{team}:{person}")]
    return [row for row in rows if not person or row[0] == person]


@router.post("/webhooks/slack")
async def slack_events(request: Request):
    """Verify -> find the user Slack names -> publish -> answer within Slack's 3 seconds."""
    ctx = get_ctx()
    if not ctx.settings.slack_signing_secret:
        raise AppError(503, "not_configured", "Slack is not configured")
    raw = await request.body()
    if not SignatureVerifier(ctx.settings.slack_signing_secret).is_valid_request(raw, dict(request.headers)):
        raise AppError(401, "bad_signature", "Invalid Slack signature")
    payload = json.loads(raw)
    if payload.get("type") == "url_verification":
        return {"challenge": payload.get("challenge")}
    if payload.get("type") != "event_callback":
        return {"ok": True}
    team = payload.get("team_id")
    for auth in (payload.get("authorizations") or [])[:10]:
        if not auth.get("user_id"):
            continue
        for _, route in (await _connected(ctx, auth.get("team_id") or team, auth["user_id"]))[:1]:
            await ctx.bus.publish({
                "type": "webhook", "uid": route["uid"], "signal": route["signal"],
                "payload": {"event": payload.get("event"), "team_id": team, "event_id": payload.get("event_id")},
            })
    return {"ok": True}


class SlackClient(ApiClient):
    name = "Slack"
    base_url = "https://slack.com/api"
    provider = SLACK

    async def call(self, method: str, **params: str) -> dict[str, Any]:
        """Slack reports most errors in a normal answer: {"ok": false, "error": "..."}."""
        body = await self.request("POST", f"/{method}", data=params)
        if not body.get("ok"):
            if body.get("error") in ("invalid_auth", "token_revoked", "account_inactive", "not_authed"):
                raise ReauthRequired(f"Slack: {body.get('error')}")
            log.warning("slack api %s failed: %s", method, body.get("error"))
        return body

    async def members(self, channel: str) -> set[str]:
        """Everyone in a conversation."""
        found: set[str] = set()
        params = {"channel": channel, "limit": "999"}
        while True:
            body = await self.call("conversations.members", **params)
            found.update(body.get("members") or [])
            params["cursor"] = (body.get("response_metadata") or {}).get("next_cursor") or ""
            if not params["cursor"]:
                return found


class SlackConnector(OAuthConnector):
    info = SignalInfo(
        id="slack", name="Slack", category="messaging", provider="Slack", mode=Mode.PUSH, connect="oauth",
        description="Channels, private channels and direct messages",
    )
    webhooks = router
    provider = SLACK
    scopes = [
        "channels:history", "groups:history", "im:history", "mpim:history",
        "users:read", "channels:read", "groups:read", "im:read", "mpim:read",
    ]

    def __init__(self) -> None:
        self._people: dict[str, str] = {}  # small per-instance caches: id -> name
        self._conversations: dict[tuple[str, str], dict[str, Any]] = {}

    def credentials(self, tok):
        user, team = tok.get("authed_user") or {}, tok.get("team") or {}
        if not user.get("access_token"):
            raise AppError(400, "oauth_failed", "Slack did not return a user token")
        return {
            "access_token": user["access_token"], "slack_user_id": user.get("id"),
            "team_id": team.get("id"), "team_name": team.get("name"),
        }

    async def account(self, ctx, rec, tok):
        creds = rec.credentials
        creds["team_url"] = (await SlackClient(ctx, rec).call("auth.test")).get("url")
        for key, _ in await ctx.store.find_routes(rec.uid, type_="slack"):  # signed in again, maybe as someone else
            await ctx.store.delete_route(key)
        await ctx.store.put_route(
            f"slack:{creds['team_id']}:{creds['slack_user_id']}:{rec.uid}",
            {"type": "slack", "uid": rec.uid, "signal": rec.signal},
        )
        return creds["team_name"] or "Slack workspace"

    async def disconnect(self, ctx, conn, rec):
        creds = rec.credentials if rec else {}
        if not creds.get("access_token"):
            return
        same_account = await _connected(ctx, creds.get("team_id"), creds.get("slack_user_id") or "-")
        if any(route["uid"] != rec.uid for _, route in same_account):
            return  # another SignalHub user connected this Slack account too, and Slack would switch both off
        try:
            await SlackClient(ctx, rec).call("auth.revoke")
        except Exception:
            log.warning("slack auth.revoke failed (ignored)")

    async def _person(self, client: SlackClient, user_id: str | None) -> str | None:
        if not user_id:
            return None
        if user_id not in self._people:
            u = (await client.call("users.info", user=user_id)).get("user") or {}
            prof = u.get("profile") or {}
            self._people[user_id] = prof.get("display_name") or prof.get("real_name") or u.get("name") or user_id
        return self._people[user_id]

    async def _conversation(self, client: SlackClient, channel: str, channel_type: str | None) -> dict[str, Any]:
        key = (client.rec.uid, channel)  # a direct message has a different name for each side
        if key not in self._conversations:
            ch = (await client.call("conversations.info", channel=channel)).get("channel") or {}
            if channel_type == "im" or ch.get("is_im"):
                found = {"type": "direct", "name": await self._person(client, ch.get("user"))}
            elif channel_type == "mpim" or ch.get("is_mpim"):
                found = {"type": "group", "name": None}
            else:
                found = {"type": "channel", "name": f"#{ch.get('name') or channel}"}
            self._conversations[key] = found
        return self._conversations[key]

    async def _pass_on(self, ctx: AppContext, client: SlackClient, payload: dict[str, Any], channel: str) -> None:
        others = [(person, route) for person, route in await _connected(ctx, client.rec.credentials.get("team_id"))
                  if route["uid"] != client.rec.uid]
        if not others:
            return
        members = await client.members(channel)  # asked every time: nobody gets messages after leaving
        for route in {route["uid"]: route for person, route in others if person in members}.values():
            await ctx.bus.publish({
                "type": "webhook", "uid": route["uid"], "signal": route["signal"], "payload": {**payload, "passedOn": True},
            })

    async def _plain_text(self, client: SlackClient, text: str) -> str:
        for user_id in set(_USER_MENTION.findall(text)):
            name = await self._person(client, user_id)
            text = re.sub(rf"<@{user_id}(?:\|[^>]*)?>", f"@{name}", text)
        text = _CHANNEL.sub(r"#\1", text)
        text = _LINK.sub(r"\2 (\1)", text)
        text = _BARE_LINK.sub(r"\1", text)
        return text.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")

    async def handle(self, ctx, conn, rec, event):
        payload = event.get("payload") or {}
        ev = payload.get("event") or {}
        if ev.get("type") != "message" or ev.get("subtype") in _SKIP_SUBTYPES or not ev.get("ts"):
            return []
        client, creds = SlackClient(ctx, rec), rec.credentials
        channel, ts = ev.get("channel"), ev["ts"]
        if not payload.get("passedOn") and not ev.get("is_ephemeral"):  # ephemeral: only this person can see it
            await self._pass_on(ctx, client, payload, channel)
        team = payload.get("team_id") or creds.get("team_id")
        author = await self._person(client, ev.get("user")) or (ev.get("bot_profile") or {}).get("name")
        chat = await self._conversation(client, channel, ev.get("channel_type"))
        fallback = {"direct": "Direct message", "group": "Group DM"}.get(chat["type"], "Slack message")
        team_url = (creds.get("team_url") or "").rstrip("/")
        return [
            self.item(
                rec.uid, kind=Kind.MESSAGE, external_id=f"{team}:{channel}:{ts}",
                title=f"DM with {chat['name']}" if chat["type"] == "direct" and chat["name"] else chat["name"] or fallback,
                body=await self._plain_text(client, ev.get("text") or ""),
                actor=Actor(name=author, address=ev.get("user")),
                occurred_at=datetime.fromtimestamp(float(ts), UTC),
                source_url=f"{team_url}/archives/{channel}/p{ts.replace('.', '')}" if team_url else None,
                metadata={"conversation": chat, "channel": channel, "threadTs": ev.get("thread_ts")},
            )
        ]
