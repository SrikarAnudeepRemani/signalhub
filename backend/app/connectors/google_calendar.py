"""Google Calendar: events.watch push channel (doorbell) -> incremental sync with syncToken (delivery)."""

from __future__ import annotations

import logging
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import jwt
from fastapi import APIRouter, Request, Response

from app.connectors.base import PushConnector
from app.connectors.calendars import MAX_EVENTS, CalendarConnector, upcoming_event
from app.connectors.http import ApiClient
from app.connectors.oauth import OAuthConnector, OAuthProvider, token_credentials
from app.core.context import get_ctx
from app.core.errors import AppError, SyncTokenExpired
from app.core.models import Actor, Mode
from app.core.signals import SignalInfo
from app.core.util import same_secret, to_iso, utcnow

log = logging.getLogger(__name__)
router = APIRouter()

GOOGLE = OAuthProvider(
    "google",
    authorize_url="https://accounts.google.com/o/oauth2/v2/auth",
    token_url="https://oauth2.googleapis.com/token",
    client_id_setting="google_oauth_client_id",
    client_secret_setting="google_oauth_client_secret",
    extra={"access_type": "offline", "prompt": "consent", "include_granted_scopes": "true"},
)
READ_CALENDAR = "https://www.googleapis.com/auth/calendar.readonly"
CHANNEL_TTL_SECONDS = 7 * 24 * 3600
EVENTS = "/calendars/primary/events"


@router.post("/webhooks/google-calendar")
async def google_calendar_changed(request: Request):
    ctx = get_ctx()
    h = request.headers
    channel, state = h.get("x-goog-channel-id"), h.get("x-goog-resource-state")
    route = await ctx.store.get_route(f"gcal:{channel}") if channel else None
    if not route or not same_secret(route.get("token"), h.get("x-goog-channel-token")):
        return Response(status_code=204)  # unknown/stale channel: ack and ignore
    if state != "sync":  # "sync" = channel created; "exists" = something changed
        await ctx.bus.publish({"type": "webhook", "uid": route["uid"], "signal": route["signal"]})
    return Response(status_code=204)


class GoogleClient(ApiClient):
    name = "Google Calendar"
    base_url = "https://www.googleapis.com/calendar/v3"
    provider = GOOGLE
    errors = {410: SyncTokenExpired}

    async def events(self, extra: dict[str, str]) -> tuple[list[dict[str, Any]], str | None]:
        """Returns (events, the token for the next sync). Only the last page has the token, so all of them are read."""
        rows: list[dict[str, Any]] = []
        params = {"maxResults": "250", "showDeleted": "true", **extra}
        while True:
            data = await self.request("GET", EVENTS, params=params)
            rows.extend(data.get("items", []))
            if not data.get("nextPageToken"):
                return rows, data.get("nextSyncToken")
            params["pageToken"] = data["nextPageToken"]

    async def first_sync(self) -> tuple[list[dict[str, Any]], str | None]:
        """Without the years before: a large calendar would take minutes, and old events are not news."""
        return await self.events({"timeMin": to_iso(utcnow() - timedelta(days=30))})


def _event(e: dict[str, Any]) -> dict[str, Any]:
    """The fields of a Google event that a captured item and the list of next meetings have in common."""
    start, end = e.get("start") or {}, e.get("end") or {}
    video = [p.get("uri") for p in (e.get("conferenceData") or {}).get("entryPoints") or [] if p.get("entryPointType") == "video"]
    return {
        "id": e["id"], "title": e.get("summary"), "start": start.get("dateTime") or start.get("date"),
        "end": end.get("dateTime") or end.get("date"), "all_day": "date" in start, "location": e.get("location"),
        "join_url": e.get("hangoutLink") or next(iter(video), None), "url": e.get("htmlLink"),
    }


class GoogleCalendarConnector(CalendarConnector, OAuthConnector, PushConnector):
    info = SignalInfo(
        id="google_calendar", name="Google Calendar", category="calendar", provider="Google", mode=Mode.PUSH,
        connect="oauth", description="New and changed events, and your next meetings", aliases=("gcal", "google"),
    )
    webhooks = router
    provider = GOOGLE
    scopes = ["openid", "email", READ_CALENDAR]

    def credentials(self, tok):
        if tok.get("scope") and READ_CALENDAR not in tok["scope"].split():  # Google lets users untick each box
            raise AppError(400, "missing_permission", "Calendar access was not allowed. Click Connect again and tick "
                           "the box that lets SignalHub see your Google Calendar.")
        return token_credentials(tok)

    async def account(self, ctx, rec, tok):
        if not tok.get("id_token"):
            return "Google account"
        # Received directly from Google's token endpoint over TLS, so the signature adds nothing
        return jwt.decode(tok["id_token"], options={"verify_signature": False}).get("email") or "Google account"

    async def subscribe(self, ctx, rec):
        channel_id, token = str(uuid4()), secrets.token_urlsafe(24)
        resp = await GoogleClient(ctx, rec).request("POST", f"{EVENTS}/watch", json={
            "id": channel_id, "type": "web_hook", "token": token,
            "address": f"{ctx.settings.api_base_url.rstrip('/')}/webhooks/google-calendar",
            "params": {"ttl": str(CHANNEL_TTL_SECONDS)},
        })
        expires = datetime.fromtimestamp(int(resp["expiration"]) / 1000, UTC) if resp.get("expiration") else None
        rec.subscription = {
            "channelId": channel_id, "resourceId": resp.get("resourceId"), "token": token,
            "expiresAt": to_iso(expires) if expires else None,
        }
        await self.remember(ctx, rec, f"gcal:{channel_id}", expires, token=token)

    async def unsubscribe(self, ctx, rec):
        sub = rec.subscription or {}
        if sub.get("channelId"):
            try:
                await GoogleClient(ctx, rec).request(
                    "POST", "/channels/stop", json={"id": sub["channelId"], "resourceId": sub.get("resourceId")})
            except Exception:
                log.warning("google channel stop failed (ignored)")
            await ctx.store.delete_route(f"gcal:{sub['channelId']}")
        rec.subscription = {}

    async def disconnect(self, ctx, conn, rec):
        await super().disconnect(ctx, conn, rec)
        token = rec and (rec.credentials.get("refresh_token") or rec.credentials.get("access_token"))
        if token:
            try:
                await ctx.http.post("https://oauth2.googleapis.com/revoke", data={"token": token})
            except Exception:
                log.warning("google token revoke failed (ignored)")

    async def on_connected(self, ctx, conn, rec):
        events, rec.cursor["syncToken"] = await GoogleClient(ctx, rec).first_sync()
        events = [e for e in events if e.get("status") != "cancelled"]
        latest = sorted(events, key=lambda e: e.get("updated") or "", reverse=True)[:5]
        await self.start_push(ctx, rec)
        await self.refresh_upcoming(ctx, rec)
        return [i for e in latest if (i := self.to_item(rec.uid, e, backfill=True))]

    async def sync(self, ctx, conn, rec):
        client, token = GoogleClient(ctx, rec), rec.cursor.get("syncToken")
        try:
            if not token:
                raise SyncTokenExpired()
            events, new_token = await client.events({"syncToken": token})
        except SyncTokenExpired:  # full resync; history is not re-captured
            _, rec.cursor["syncToken"] = await client.first_sync()
            return []
        if new_token:
            rec.cursor["syncToken"] = new_token
        await self.refresh_upcoming(ctx, rec, changed=bool(events))
        return [i for e in events if (i := self.to_item(rec.uid, e))]

    async def upcoming(self, ctx, rec, start, end):
        data = await GoogleClient(ctx, rec).request("GET", EVENTS, params={
            "singleEvents": "true", "orderBy": "startTime", "maxResults": str(MAX_EVENTS),
            "timeMin": to_iso(start), "timeMax": to_iso(end),
        })

        def coming(e: dict[str, Any]) -> bool:
            declined = any(a.get("self") and a.get("responseStatus") == "declined" for a in e.get("attendees") or [])
            return bool(e.get("id")) and not declined and e.get("status") != "cancelled"

        return [upcoming_event(**_event(e)) for e in data.get("items", []) if coming(e)]

    def to_item(self, uid: str, e: dict[str, Any], backfill: bool = False):
        if e.get("status") == "cancelled" or not e.get("id"):
            return None
        organizer = e.get("organizer") or {}
        return self.event_item(
            uid, **_event(e), description=e.get("description"), changed_at=e.get("updated"),
            organizer=Actor(name=organizer.get("displayName"), address=organizer.get("email")), backfill=backfill,
        )
