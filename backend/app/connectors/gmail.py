# In simple words: Captures Gmail, both received and sent emails. Google tells us through Pub/Sub that the
# mailbox changed, and we ask for what is new since our last position (the historyId).

"""Gmail: users.watch -> Pub/Sub topic "gmail-push" -> our webhook (doorbell) -> history.list (delivery)."""

from __future__ import annotations

import asyncio
import base64
import html
import json
import logging
from datetime import UTC, datetime, timedelta
from email.utils import getaddresses, parseaddr
from typing import Any
from urllib.parse import quote

import jwt
from fastapi import APIRouter, Request, Response

from app.connectors.base import PushConnector
from app.connectors.google import GOOGLE, GoogleConnector
from app.connectors.http import ApiClient
from app.core.context import get_ctx
from app.core.errors import PermanentError, SyncTokenExpired
from app.core.models import Actor, Kind, Mode
from app.core.signals import SignalInfo
from app.core.util import strip_html, utcnow

log = logging.getLogger(__name__)
router = APIRouter()

WEBHOOK = "/webhooks/gmail"
TOPIC = "gmail-push"  # created by infra/bootstrap.sh, connected to the webhook by infra/wire.sh
CAPTURED = {"INBOX", "SENT"}
IGNORED = {"DRAFT", "SPAM", "TRASH"}
RENEW_AFTER = timedelta(days=1)  # Google stops after 7 days and advises a daily renewal, which also syncs
CATCH_UP = 25  # emails to look at when the saved position is too old
MAX_HTML = 200_000
_google_keys = jwt.PyJWKClient("https://www.googleapis.com/oauth2/v3/certs")  # keeps the keys for a few minutes


def _sender_of(token: str, audience: str) -> str | None:
    """The service account that signed this request, checked against Google's public keys."""
    key = _google_keys.get_signing_key_from_jwt(token)
    claims = jwt.decode(token, key.key, algorithms=["RS256"], audience=audience,
                        issuer=["https://accounts.google.com", "accounts.google.com"])
    return claims.get("email") if claims.get("email_verified") else None


@router.post(WEBHOOK)
async def gmail_changed(request: Request):
    """Check that it is our own Pub/Sub subscription, find everyone who connected this mailbox, publish."""
    ctx = get_ctx()
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        return Response(status_code=403)
    try:
        sender = await asyncio.to_thread(_sender_of, token, f"{ctx.settings.api_base_url.rstrip('/')}{WEBHOOK}")
    except jwt.PyJWKClientConnectionError:
        return Response(status_code=503)  # Google's keys could not be read: Pub/Sub sends it again
    except jwt.PyJWTError:
        return Response(status_code=403)
    if sender != f"signalhub-invoker@{ctx.settings.gcp_project_id}.iam.gserviceaccount.com":
        return Response(status_code=403)
    try:
        note = json.loads(base64.urlsafe_b64decode((await request.json())["message"]["data"]))
        mailbox = note["emailAddress"].lower()
    except (ValueError, KeyError, TypeError, AttributeError):
        log.warning("unreadable gmail notification dropped")
        return Response(status_code=204)
    if mailbox:
        for _, route in await ctx.store.routes_with_prefix(f"gmail:{mailbox}:"):
            await ctx.bus.publish({"type": "webhook", "uid": route["uid"], "signal": route["signal"]})
    return Response(status_code=204)


class GmailClient(ApiClient):
    name = "Gmail"
    base_url = "https://gmail.googleapis.com/gmail/v1/users/me"
    provider = GOOGLE
    errors = {404: SyncTokenExpired}  # history.list: the saved position is too old

    async def added(self, since: str) -> tuple[list[str], str]:
        """Returns (ids of the emails that came in or were sent since then, the new position)."""
        ids: dict[str, None] = {}  # keeps the order, without repeats
        params = {"startHistoryId": since, "historyTypes": "messageAdded", "maxResults": "500"}
        while True:
            data = await self.request("GET", "/history", params=params)
            for row in data.get("history", []):
                for added in row.get("messagesAdded", []):
                    if _wanted(added["message"]):
                        ids[added["message"]["id"]] = None
            if not data.get("nextPageToken"):
                return list(ids), str(data.get("historyId") or since)
            params["pageToken"] = data["nextPageToken"]

    async def newest(self, count: int) -> list[str]:
        data = await self.request("GET", "/messages", params={"q": "{in:inbox in:sent} -in:drafts", "maxResults": str(count)})
        return [m["id"] for m in data.get("messages", [])]

    async def read(self, ids: list[str]) -> list[dict[str, Any]]:
        few = asyncio.Semaphore(5)  # Gmail limits requests per person and second

        async def one(id_: str) -> dict[str, Any]:
            async with few:
                return await self.request("GET", f"/messages/{id_}", params={"format": "full"}, ok_404=True)

        return [m for m in await asyncio.gather(*(one(i) for i in ids)) if m]  # {} = deleted in the meantime


def _wanted(message: dict[str, Any]) -> bool:
    labels = set(message.get("labelIds") or [])
    return bool(labels & CAPTURED) and not labels & IGNORED


def _received_at(message: dict[str, Any]) -> datetime | None:
    ms = message.get("internalDate")
    return datetime.fromtimestamp(int(ms) / 1000, UTC) if ms else None


def _part(payload: dict[str, Any], mime: str) -> str:
    """The first text of this type. An email is a tree of parts, and attachments have a file name."""
    data = (payload.get("body") or {}).get("data")
    if payload.get("mimeType") == mime and data and not payload.get("filename"):
        return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8", "replace")
    return next((text for p in payload.get("parts") or [] if (text := _part(p, mime))), "")


def _text(message: dict[str, Any]) -> str:
    payload = message.get("payload") or {}
    return (
        _part(payload, "text/plain").strip()
        or strip_html(_part(payload, "text/html")[:MAX_HTML])
        or html.unescape(message.get("snippet") or "")
    )


class GmailConnector(GoogleConnector, PushConnector):
    info = SignalInfo(
        id="gmail", name="Gmail", category="email", provider="Google", mode=Mode.PUSH, connect="oauth",
        description="Email you receive and send in Gmail", aliases=("google mail",),
    )
    webhooks = router
    read_scope = "https://www.googleapis.com/auth/gmail.readonly"
    permission = ("Gmail", "your email")

    async def subscribe(self, ctx, rec):
        s = ctx.settings
        if not s.gcp_project_id or not s.api_base_url.startswith("https://"):
            raise PermanentError(400, "Google cannot reach this server")
        await GmailClient(ctx, rec).request("POST", "/watch", json={
            "topicName": f"projects/{s.gcp_project_id}/topics/{TOPIC}",
            "labelIds": sorted(CAPTURED), "labelFilterBehavior": "INCLUDE",
        })
        mailbox = rec.cursor["mailbox"]
        rec.subscription = {"mailbox": mailbox}
        # Two people can connect the same mailbox, so the user is part of the key
        await self.remember(ctx, rec, f"gmail:{mailbox}:{rec.uid}", utcnow() + RENEW_AFTER)

    async def unsubscribe(self, ctx, rec):
        mailbox = rec.subscription.get("mailbox") or rec.cursor.get("mailbox")
        if mailbox:
            await ctx.store.delete_route(f"gmail:{mailbox}:{rec.uid}")
            if not await ctx.store.routes_with_prefix(f"gmail:{mailbox}:"):  # stop() ends it for everyone
                try:
                    await GmailClient(ctx, rec).request("POST", "/stop")
                except Exception:
                    log.warning("gmail stop failed (ignored)")
        rec.subscription = {}

    async def renew(self, ctx, conn, rec, force=False):
        await self.subscribe(ctx, rec)  # a new watch replaces the old one, without a gap

    async def on_connected(self, ctx, conn, rec):
        client = GmailClient(ctx, rec)
        profile = await client.request("GET", "/profile")
        rec.cursor = {"historyId": str(profile["historyId"]), "mailbox": profile["emailAddress"].lower()}
        await ctx.vault.save_state(rec)  # Gmail notifies us at once, and that sync needs the position
        await self.start_push(ctx, rec)
        return self._items(rec, await client.read(await client.newest(5)), backfill=True)

    async def sync(self, ctx, conn, rec):
        if not rec.cursor.get("historyId"):  # the first read failed
            return await self.on_connected(ctx, conn, rec)
        client = GmailClient(ctx, rec)
        try:
            ids, position = await client.added(rec.cursor["historyId"])
            messages = await client.read(ids)
        except SyncTokenExpired:
            position = str((await client.request("GET", "/profile"))["historyId"])  # first, so nothing falls between
            messages = [
                m for m in await client.read(await client.newest(CATCH_UP))
                if not conn.connected_at or (_received_at(m) or conn.connected_at) >= conn.connected_at
            ]
        rec.cursor["historyId"] = position
        return self._items(rec, messages)

    def _items(self, rec, messages: list[dict[str, Any]], backfill: bool = False):
        return [self.to_item(rec.uid, rec.cursor["mailbox"], m, backfill) for m in messages if _wanted(m)]

    def to_item(self, uid: str, mailbox: str, m: dict[str, Any], backfill: bool = False):
        headers = {h["name"].lower(): h["value"] for h in (m.get("payload") or {}).get("headers") or []}
        name, address = parseaddr(headers.get("from", ""))
        sent = "INBOX" not in m["labelIds"]  # an email to yourself has both labels, and counts as received
        to = ", ".join(n or a for n, a in getaddresses([headers.get("to", "")]) if n or a)
        text = _text(m)
        return self.item(
            uid, kind=Kind.EMAIL, external_id=m["id"], title=headers.get("subject") or "(no subject)",
            body=f"To: {to}\n{text}" if sent and to else text,
            actor=Actor(name=name or None, address=address or None), occurred_at=_received_at(m),
            source_url=f"https://mail.google.com/mail/?authuser={quote(mailbox)}#all/{m['id']}",
            metadata={"direction": "sent" if sent else "received", "threadId": m.get("threadId")}, backfill=backfill,
        )
