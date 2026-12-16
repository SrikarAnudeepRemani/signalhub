"""Microsoft Teams chats (1:1, group, meeting) via Microsoft Graph.

One subscription per user covers every chat the user is in (`/users/{id}/chats/getAllMessages`, delegated
`Chat.Read`). Each notification names the new message, so we fetch exactly that one. `sync()` is the safety
net: it reads chats whose last message is newer than the cursor, and is also what runs every minute if
Microsoft refuses the subscription (see `switch_to_poll`).
"""

from __future__ import annotations

import logging
import re
from datetime import timedelta
from typing import Any

from app.connectors.base import Connector, switch_to_poll
from app.connectors.msgraph import (
    BASE_SCOPES,
    GraphClient,
    MicrosoftOAuthMixin,
    create_subscription,
    delete_subscription,
    renew_subscription,
)
from app.core.models import Actor, Kind, make_item
from app.core.signals import SignalId
from app.core.util import parse_iso, strip_html, to_iso, utcnow

log = logging.getLogger(__name__)

# "chats('19:abc@unq.gbl.spaces')/messages('1612293113399')". Ids are re-checked before use in a URL.
_MESSAGE_REF = re.compile(r"chats\('([\w:@.\-]+)'\)/messages\('(\d+)'\)$")


def _sender(message: dict[str, Any]) -> str:
    frm = message.get("from") or {}
    return ((frm.get("user") or {}).get("displayName") or (frm.get("application") or {}).get("displayName") or "Someone")


def _resource(rec) -> str:
    return f"/users/{rec.credentials['ms_user_id']}/chats/getAllMessages"


class TeamsChatConnector(MicrosoftOAuthMixin, Connector):
    signal = SignalId.TEAMS
    scopes = [*BASE_SCOPES, "Chat.Read"]

    async def _chats(self, client: GraphClient) -> list[dict[str, Any]]:
        data = await client.request("GET", "/me/chats", params={"$expand": "lastMessagePreview", "$top": "50"})
        chats = data.get("value", [])
        chats.sort(key=lambda c: (c.get("lastMessagePreview") or {}).get("createdDateTime") or "", reverse=True)
        return chats

    async def on_connected(self, ctx, conn, rec):
        client = GraphClient(ctx, rec)
        chats = await self._chats(client)
        rec.cursor["since"] = to_iso(utcnow())
        items = []
        for chat in chats[:3]:
            preview = chat.get("lastMessagePreview") or {}
            if preview.get("id") and not preview.get("isDeleted") and not self._own_bot(ctx, chat["id"], preview):
                items.append(self.to_item(rec.uid, chat, preview, backfill=True))
        try:
            await create_subscription(ctx, client, rec, resource=_resource(rec), change_type="created")
        except Exception as e:
            log.warning("teams subscription failed; falling back to polling: %s", e)
            await switch_to_poll(ctx, rec.uid, rec.signal, str(e))
        return items

    async def handle(self, ctx, conn, rec, event):
        refs = [m.groups() for r in (event.get("payload") or {}).get("resources") or [] if (m := _MESSAGE_REF.search(r))]
        if not refs:
            return await self.sync(ctx, conn, rec)
        client = GraphClient(ctx, rec)
        chats: dict[str, dict[str, Any]] = {}
        items = []
        not_found = False
        for chat_id, message_id in dict.fromkeys(refs):
            if self._own_bot(ctx, chat_id):
                continue
            msg = await client.request("GET", f"/chats/{chat_id}/messages/{message_id}", ok_404=True)
            not_found = not_found or not msg
            if msg.get("messageType") != "message" or msg.get("deletedDateTime") or self._own_bot(ctx, chat_id, msg):
                continue
            if chat_id not in chats:
                chats[chat_id] = await client.request("GET", f"/chats/{chat_id}", ok_404=True) or {"id": chat_id}
            items.append(self.to_item(rec.uid, {**chats[chat_id], "id": chat_id}, msg))
        if not_found:  # the notification can arrive before the message is readable
            items += await self.sync(ctx, conn, rec)
        return items

    async def sync(self, ctx, conn, rec):
        client = GraphClient(ctx, rec)
        since = parse_iso(rec.cursor.get("since")) or utcnow() - timedelta(minutes=5)
        newest = since
        items = []
        for chat in await self._chats(client):
            preview = chat.get("lastMessagePreview") or {}
            last = parse_iso(preview.get("createdDateTime"))
            if not last or last <= since:
                break  # chats are sorted by last message time
            data = await client.request(
                "GET", f"/chats/{chat['id']}/messages", params={"$top": "20", "$orderby": "createdDateTime desc"}
            )
            for msg in data.get("value", []):
                created = parse_iso(msg.get("createdDateTime"))
                if not created or created <= since:
                    continue
                newest = max(newest, created)
                if msg.get("messageType") != "message" or msg.get("deletedDateTime") or self._own_bot(ctx, chat["id"], msg):
                    continue
                items.append(self.to_item(rec.uid, chat, msg))
        if newest > since:
            rec.cursor["since"] = to_iso(newest)
        return items

    async def renew(self, ctx, conn, rec, force=False):
        await renew_subscription(
            ctx, GraphClient(ctx, rec), rec, resource=_resource(rec), change_type="created", force=force
        )

    async def disconnect(self, ctx, conn, rec):
        if rec:
            await delete_subscription(ctx, GraphClient(ctx, rec), rec)

    @staticmethod
    def _own_bot(ctx, chat_id: str, msg: dict[str, Any] | None = None) -> bool:
        """Our own bot announces captured items in Teams. Capturing that chat would announce it again, forever."""
        bot_id = ctx.settings.teams_bot_client_id
        if not bot_id:
            return False
        app = ((msg or {}).get("from") or {}).get("application") or {}
        return bot_id in chat_id or app.get("id") == bot_id  # 1:1 chat ids contain both members' ids

    def to_item(self, uid: str, chat: dict[str, Any], msg: dict[str, Any], backfill: bool = False):
        sender = _sender(msg)
        topic = chat.get("topic")
        kind_label = {"oneOnOne": "Chat", "group": "Group chat", "meeting": "Meeting chat"}.get(chat.get("chatType"), "Chat")
        return make_item(
            user_id=uid, signal=self.signal, kind=Kind.MESSAGE, external_id=f"{chat['id']}:{msg['id']}",
            title=topic or f"{kind_label} · {sender}",
            body=strip_html((msg.get("body") or {}).get("content")),
            actor=Actor(name=sender), occurred_at=parse_iso(msg.get("createdDateTime")),
            source_url=msg.get("webUrl") or chat.get("webUrl"),
            metadata={"chatId": chat["id"], "chatType": chat.get("chatType")},
            backfill=backfill,
        )
