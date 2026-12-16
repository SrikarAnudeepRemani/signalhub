"""Slack: Events API with user-scoped event subscriptions. The event itself carries the message,
so there is no cursor; idempotency comes from the deterministic id (team:channel:ts).
"""

from __future__ import annotations

import logging
import re
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from app.connectors.base import Connector, ConnectResult
from app.connectors.oauth import SLACK, exchange_code, start_oauth
from app.core.errors import AppError, ReauthRequired, TransientError
from app.core.models import Actor, ConnectStart, Kind, make_item
from app.core.signals import SignalId
from app.core.vault import SecretRecord

if TYPE_CHECKING:
    from app.core.context import AppContext

log = logging.getLogger(__name__)

USER_SCOPES = [
    "channels:history", "groups:history", "im:history", "mpim:history",
    "users:read", "channels:read", "groups:read", "im:read", "mpim:read",
]
_SKIP_SUBTYPES = {
    "message_changed", "message_deleted", "channel_join", "channel_leave", "channel_topic",
    "channel_purpose", "channel_name", "bot_add", "bot_remove", "group_join", "group_leave",
}
_USER_MENTION = re.compile(r"<@([UW][A-Z0-9]+)(?:\|[^>]*)?>")
_LINK = re.compile(r"<(https?://[^|>]+)\|([^>]+)>")
_BARE_LINK = re.compile(r"<(https?://[^>]+)>")
_CHANNEL = re.compile(r"<#C[A-Z0-9]+\|([^>]*)>")


async def slack_api(ctx: AppContext, method: str, token: str, **params: str) -> dict[str, Any]:
    resp = await ctx.http.post(
        f"https://slack.com/api/{method}", data=params, headers={"Authorization": f"Bearer {token}"}
    )
    if resp.status_code == 429 or resp.status_code >= 500:
        raise TransientError(f"Slack {method} {resp.status_code}")
    body = resp.json()
    if not body.get("ok"):
        if body.get("error") in ("invalid_auth", "token_revoked", "account_inactive", "not_authed"):
            raise ReauthRequired(f"Slack: {body.get('error')}")
        log.warning("slack api %s failed: %s", method, body.get("error"))
    return body


class SlackConnector(Connector):
    signal = SignalId.SLACK

    def __init__(self) -> None:
        self._names: dict[str, str] = {}  # small per-instance cache (user/channel ids -> names)

    async def begin_connect(self, ctx, uid, return_to):
        url = await start_oauth(ctx, SLACK, uid=uid, signal=self.signal.value, scopes=USER_SCOPES, return_to=return_to)
        return ConnectResult(ConnectStart(signal=self.signal, kind="oauth", auth_url=url))

    async def complete_oauth(self, ctx, uid, code, verifier):
        tok = await exchange_code(ctx, SLACK, code, verifier)
        user = tok.get("authed_user") or {}
        team = tok.get("team") or {}
        if not user.get("access_token"):
            raise AppError(400, "oauth_failed", "Slack did not return a user token")
        auth = await slack_api(ctx, "auth.test", user["access_token"])
        rec = SecretRecord(
            uid=uid, signal=self.signal.value,
            credentials={
                "access_token": user["access_token"], "slack_user_id": user.get("id"),
                "team_id": team.get("id"), "team_name": team.get("name"), "team_url": auth.get("url"),
            },
        )
        await ctx.store.put_route(
            f"slack:{team.get('id')}:{user.get('id')}", {"type": "slack", "uid": uid, "signal": self.signal.value}
        )
        return rec, team.get("name") or "Slack workspace"

    async def disconnect(self, ctx, conn, rec):
        if rec and rec.credentials.get("access_token"):
            try:
                await slack_api(ctx, "auth.revoke", rec.credentials["access_token"])
            except Exception:
                log.warning("slack auth.revoke failed (ignored)")

    async def _user_name(self, ctx, token: str, user_id: str | None) -> str | None:
        if not user_id:
            return None
        if user_id not in self._names:
            body = await slack_api(ctx, "users.info", token, user=user_id)
            u = body.get("user") or {}
            prof = u.get("profile") or {}
            self._names[user_id] = prof.get("display_name") or prof.get("real_name") or u.get("name") or user_id
        return self._names[user_id]

    async def _channel_label(self, ctx, token: str, channel: str, channel_type: str | None) -> str:
        key = f"ch:{channel}"
        if key not in self._names:
            body = await slack_api(ctx, "conversations.info", token, channel=channel)
            ch = body.get("channel") or {}
            if channel_type == "im" or ch.get("is_im"):
                other = await self._user_name(ctx, token, ch.get("user"))
                label = f"DM with {other}" if other else "Direct message"
            elif channel_type == "mpim" or ch.get("is_mpim"):
                label = "Group DM"
            else:
                label = f"#{ch.get('name') or channel}"
            self._names[key] = label
        return self._names[key]

    async def _plain_text(self, ctx, token: str, text: str) -> str:
        for user_id in set(_USER_MENTION.findall(text)):
            name = await self._user_name(ctx, token, user_id)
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
        creds = rec.credentials
        token = creds["access_token"]
        channel, ts = ev.get("channel"), ev["ts"]
        team = payload.get("team_id") or creds.get("team_id")
        author = await self._user_name(ctx, token, ev.get("user")) or (ev.get("bot_profile") or {}).get("name")
        team_url = (creds.get("team_url") or "").rstrip("/")
        return [
            make_item(
                user_id=rec.uid, signal=self.signal, kind=Kind.MESSAGE, external_id=f"{team}:{channel}:{ts}",
                title=await self._channel_label(ctx, token, channel, ev.get("channel_type")),
                body=await self._plain_text(ctx, token, ev.get("text") or ""),
                actor=Actor(name=author, address=ev.get("user")),
                occurred_at=datetime.fromtimestamp(float(ts), UTC),
                source_url=f"{team_url}/archives/{channel}/p{ts.replace('.', '')}" if team_url else None,
                metadata={"channel": channel, "channelType": ev.get("channel_type"), "threadTs": ev.get("thread_ts")},
            )
        ]
