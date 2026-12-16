"""Google Calendar: events.watch push channel (doorbell) -> incremental sync with syncToken (delivery)."""

from __future__ import annotations

import logging
import secrets
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any
from uuid import uuid4

import jwt

from app.connectors import upcoming
from app.connectors.base import Connector, ConnectResult, switch_to_poll
from app.connectors.oauth import GOOGLE, access_token, exchange_code, start_oauth, token_credentials
from app.core.errors import AppError, PermanentError, ReauthRequired, SyncTokenExpired, TransientError
from app.core.models import Actor, ConnectStart, Kind, make_item
from app.core.signals import SignalId
from app.core.util import parse_iso, provider_error, to_iso
from app.core.vault import SecretRecord

if TYPE_CHECKING:
    from app.core.context import AppContext

log = logging.getLogger(__name__)

API = "https://www.googleapis.com/calendar/v3"
CALENDAR_SCOPES = {"https://www.googleapis.com/auth/calendar.readonly", "https://www.googleapis.com/auth/calendar"}
SCOPES = ["openid", "email", "https://www.googleapis.com/auth/calendar.readonly"]
CHANNEL_TTL_SECONDS = 7 * 24 * 3600


class GoogleClient:
    def __init__(self, ctx: AppContext, rec: SecretRecord) -> None:
        self.ctx = ctx
        self.rec = rec

    async def request(self, method: str, path: str, *, params=None, json=None) -> dict[str, Any]:
        url = path if path.startswith("https://") else f"{API}{path}"
        token = await access_token(self.ctx, GOOGLE, self.rec)
        resp = await self.ctx.http.request(
            method, url, params=params, json=json, headers={"Authorization": f"Bearer {token}"}
        )
        if resp.status_code == 401:
            raise ReauthRequired("Google rejected the access token")
        if resp.status_code == 410:
            raise SyncTokenExpired()
        if resp.status_code == 429 or resp.status_code >= 500:
            raise TransientError(f"Google Calendar {resp.status_code}")
        if resp.status_code >= 400:
            raise PermanentError(resp.status_code, provider_error(resp.status_code, resp.text))
        return resp.json() if resp.content else {}


def _fmt(value: str | None) -> str:
    if not value:
        return "?"
    if len(value) == 10:  # all-day date
        return value
    dt = parse_iso(value)
    return dt.strftime("%a %d %b %H:%M UTC") if dt else value


class GoogleCalendarConnector(Connector):
    signal = SignalId.GOOGLE_CALENDAR

    async def begin_connect(self, ctx, uid, return_to):
        url = await start_oauth(
            ctx, GOOGLE, uid=uid, signal=self.signal.value, scopes=SCOPES, return_to=return_to,
            extra={"access_type": "offline", "prompt": "consent", "include_granted_scopes": "true"},
        )
        return ConnectResult(ConnectStart(signal=self.signal, kind="oauth", auth_url=url))

    async def complete_oauth(self, ctx, uid, code, verifier):
        tok = await exchange_code(ctx, GOOGLE, code, verifier)
        if tok.get("scope") and not CALENDAR_SCOPES & set(tok["scope"].split()):  # Google lets users untick each box
            raise AppError(400, "missing_permission", "Calendar access was not allowed. Click Connect again and tick "
                           "the box that lets SignalHub see your Google Calendar.")
        rec = SecretRecord(uid=uid, signal=self.signal.value, credentials=token_credentials(tok))
        email = None
        if tok.get("id_token"):  # received directly from Google's token endpoint over TLS
            email = jwt.decode(tok["id_token"], options={"verify_signature": False}).get("email")
        return rec, email or "Google account"

    async def _list(self, client: GoogleClient, extra: dict[str, str], max_pages: int = 20):
        events: list[dict[str, Any]] = []
        page_token = None
        for _ in range(max_pages):
            params = {"maxResults": "250", "showDeleted": "true", **extra}
            if page_token:
                params["pageToken"] = page_token
            data = await client.request("GET", "/calendars/primary/events", params=params)
            events.extend(data.get("items", []))
            page_token = data.get("nextPageToken")
            if not page_token:
                return events, data.get("nextSyncToken")
        return events, None

    async def _watch(self, ctx: AppContext, client: GoogleClient, rec: SecretRecord) -> None:
        channel_id, token = str(uuid4()), secrets.token_urlsafe(24)
        resp = await client.request(
            "POST", "/calendars/primary/events/watch",
            json={
                "id": channel_id, "type": "web_hook", "token": token,
                "address": f"{ctx.settings.api_base_url.rstrip('/')}/webhooks/google-calendar",
                "params": {"ttl": str(CHANNEL_TTL_SECONDS)},
            },
        )
        expires = datetime.fromtimestamp(int(resp["expiration"]) / 1000, UTC) if resp.get("expiration") else None
        rec.subscription = {
            "channelId": channel_id, "resourceId": resp.get("resourceId"), "token": token,
            "expiresAt": to_iso(expires) if expires else None,
        }
        await ctx.store.put_route(
            f"gcal:{channel_id}", {"type": "gcal", "uid": rec.uid, "signal": rec.signal, "token": token}
        )
        await ctx.store.put_connection(rec.uid, rec.signal, {"mode": "push", "subscriptionExpiresAt": expires, "notice": None})

    async def _stop(self, ctx: AppContext, client: GoogleClient, rec: SecretRecord) -> None:
        sub = rec.subscription or {}
        if sub.get("channelId"):
            try:
                await client.request("POST", "/channels/stop", json={"id": sub["channelId"], "resourceId": sub.get("resourceId")})
            except Exception:
                log.warning("google channel stop failed (ignored)")
            await ctx.store.delete_route(f"gcal:{sub['channelId']}")
        rec.subscription = {}

    async def on_connected(self, ctx, conn, rec):
        client = GoogleClient(ctx, rec)
        events, sync_token = await self._list(client, {})
        rec.cursor["syncToken"] = sync_token
        latest = sorted((e for e in events if e.get("status") != "cancelled"), key=lambda e: e.get("updated") or "", reverse=True)
        items = [i for e in latest[:5] if (i := self.to_item(rec.uid, e, backfill=True))]
        try:
            await self._watch(ctx, client, rec)
        except Exception as e:
            log.warning("google watch failed; falling back to polling: %s", e)
            await switch_to_poll(ctx, rec.uid, rec.signal, str(e))
        await upcoming.refresh(ctx, rec, lambda start, end: self._upcoming(client, start, end))
        return items

    async def _upcoming(self, client: GoogleClient, start: datetime, end: datetime) -> list[dict[str, Any] | None]:
        data = await client.request("GET", "/calendars/primary/events", params={
            "singleEvents": "true", "orderBy": "startTime", "maxResults": str(upcoming.MAX_EVENTS),
            "timeMin": to_iso(start), "timeMax": to_iso(end),
        })
        out = []
        for e in data.get("items", []):
            declined = any(a.get("self") and a.get("responseStatus") == "declined" for a in e.get("attendees") or [])
            if declined or e.get("status") == "cancelled" or not e.get("id"):
                continue
            s, en = e.get("start") or {}, e.get("end") or {}
            links = [p.get("uri") for p in (e.get("conferenceData") or {}).get("entryPoints") or []
                     if p.get("entryPointType") == "video"]
            out.append(upcoming.event(
                id=e["id"], title=e.get("summary"), start=s.get("dateTime") or s.get("date"),
                end=en.get("dateTime") or en.get("date"), all_day="date" in s, location=e.get("location"),
                join_url=e.get("hangoutLink") or next(iter(links), None), url=e.get("htmlLink"),
            ))
        return out

    async def sync(self, ctx, conn, rec):
        client = GoogleClient(ctx, rec)
        token = rec.cursor.get("syncToken")
        try:
            if not token:
                raise SyncTokenExpired()
            events, new_token = await self._list(client, {"syncToken": token})
        except SyncTokenExpired:  # full resync; history is not re-captured
            _, rec.cursor["syncToken"] = await self._list(client, {})
            return []
        if new_token:
            rec.cursor["syncToken"] = new_token
        if events or upcoming.is_stale(rec):
            await upcoming.refresh(ctx, rec, lambda start, end: self._upcoming(client, start, end))
        return [i for e in events if (i := self.to_item(rec.uid, e))]

    async def renew(self, ctx, conn, rec, force=False):
        client = GoogleClient(ctx, rec)
        await self._stop(ctx, client, rec)
        await self._watch(ctx, client, rec)

    async def disconnect(self, ctx, conn, rec):
        if not rec:
            return
        await self._stop(ctx, GoogleClient(ctx, rec), rec)
        token = rec.credentials.get("refresh_token") or rec.credentials.get("access_token")
        if token:
            try:
                await ctx.http.post("https://oauth2.googleapis.com/revoke", data={"token": token})
            except Exception:
                log.warning("google token revoke failed (ignored)")

    def to_item(self, uid: str, e: dict[str, Any], backfill: bool = False):
        if e.get("status") == "cancelled" or not e.get("id"):
            return None
        start, end = e.get("start") or {}, e.get("end") or {}
        s, en = start.get("dateTime") or start.get("date"), end.get("dateTime") or end.get("date")
        organizer = e.get("organizer") or {}
        body = f"{_fmt(s)} → {_fmt(en)}" + (f" · {e['location']}" if e.get("location") else "")
        if e.get("description"):
            body += f"\n{e['description']}"
        return make_item(
            user_id=uid, signal=self.signal, kind=Kind.EVENT, external_id=e["id"],
            title=e.get("summary") or "(no title)", body=body,
            actor=Actor(name=organizer.get("displayName"), address=organizer.get("email")),
            occurred_at=parse_iso(e.get("updated")), source_url=e.get("htmlLink"),
            metadata={"start": s, "end": en, "location": e.get("location"), "meetLink": e.get("hangoutLink")},
            backfill=backfill,
        )
