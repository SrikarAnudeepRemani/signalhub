"""Microsoft Teams chats (1:1, group, meeting) via Microsoft Graph, polled every minute.

Why poll: change notifications for "all chats of a user" are not documented for delegated
permissions, so the MVP polls `/me/chats?$expand=lastMessagePreview` (cheap: 1 call/min) and only
fetches messages from chats whose last message is newer than the cursor.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from app.connectors.base import Connector
from app.connectors.msgraph import BASE_SCOPES, GraphClient, MicrosoftOAuthMixin
from app.core.models import Actor, Kind, make_item
from app.core.signals import SignalId
from app.core.util import parse_iso, strip_html, to_iso, utcnow


def _sender(message: dict[str, Any]) -> str:
    frm = message.get("from") or {}
    return ((frm.get("user") or {}).get("displayName") or (frm.get("application") or {}).get("displayName") or "Someone")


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
            preview = chat.get("lastMessagePreview")
            if preview and not preview.get("isDeleted") and preview.get("id"):
                items.append(self.to_item(rec.uid, chat, preview, backfill=True))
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
                if msg.get("messageType") != "message" or msg.get("deletedDateTime"):
                    continue
                items.append(self.to_item(rec.uid, chat, msg))
        rec.cursor["since"] = to_iso(newest)
        return items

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
