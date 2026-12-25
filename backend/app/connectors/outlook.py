# In simple words: Captures Outlook Mail and Outlook Calendar. Microsoft tells us that something changed, and we
# ask only for what is new since last time (a delta query).

"""Outlook Mail + Outlook Calendar (Graph change notifications -> delta sync)."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any
from zoneinfo import ZoneInfo

from app.connectors.calendars import MAX_EVENTS, CalendarConnector, upcoming_event
from app.connectors.msgraph import BASE_SCOPES, GraphClient, GraphDeltaConnector
from app.core.errors import AppError, PermanentError
from app.core.models import Actor, Kind, Mode
from app.core.signals import SignalInfo
from app.core.util import parse_iso, to_iso, utcnow

log = logging.getLogger(__name__)

# Microsoft fixes the window of a calendar sync when it starts. A new one starts while enough of the old one is left
WINDOW = timedelta(days=365)
WINDOW_LEFT = timedelta(days=270)
_MAIL_SELECT = "id,subject,from,receivedDateTime,bodyPreview,webLink,conversationId,isRead"
_UPCOMING_SELECT = "id,subject,start,end,isAllDay,isCancelled,location,webLink,onlineMeeting,responseStatus"


def _newest(rows: list[dict[str, Any]], field: str) -> list[dict[str, Any]]:
    return sorted((r for r in rows if "@removed" not in r), key=lambda r: r.get(field) or "", reverse=True)[:5]


class OutlookMailConnector(GraphDeltaConnector):
    info = SignalInfo(
        id="outlook_mail", name="Outlook Mail", category="email", provider="Microsoft", mode=Mode.PUSH, connect="oauth",
        description="New email in your Outlook inbox", aliases=("outlook",),
    )
    scopes = [*BASE_SCOPES, "Mail.Read"]

    def resource(self, rec):
        return "me/mailFolders('Inbox')/messages"

    async def initial_sync(self, ctx, client, rec, backfill):
        path = "/me/mailFolders/inbox/messages/delta"
        headers = {"Prefer": "odata.maxpagesize=50"}
        since = utcnow() - timedelta(days=1)
        try:
            rows, link = await client.collect(
                path, params={"$select": _MAIL_SELECT, "$filter": f"receivedDateTime ge {to_iso(since)}"}, headers=headers
            )
        except PermanentError as e:  # some tenants reject $filter on delta -> plain delta
            if e.status != 400:
                raise
            rows, link = await client.collect(path, params={"$select": _MAIL_SELECT}, headers=headers)
        rec.cursor["deltaLink"] = link
        if not backfill:
            return []
        return [i for r in _newest(rows, "receivedDateTime") if (i := self.to_item(rec.uid, r, backfill=True))]

    def to_item(self, uid, row, backfill=False):
        if "@removed" in row or not row.get("id") or "subject" not in row:
            return None
        sender = (row.get("from") or {}).get("emailAddress") or {}
        return self.item(
            uid, kind=Kind.EMAIL, external_id=row["id"],
            title=row.get("subject") or "(no subject)", body=row.get("bodyPreview") or "",
            actor=Actor(name=sender.get("name"), address=sender.get("address")),
            occurred_at=parse_iso(row.get("receivedDateTime")), source_url=row.get("webLink"),
            metadata={"conversationId": row.get("conversationId"), "isRead": row.get("isRead")},
            backfill=backfill,
        )


def _event(row: dict[str, Any]) -> dict[str, Any]:
    """The fields of a Graph event that a captured item and the list of next meetings have in common."""
    return {
        "id": row["id"], "title": row.get("subject"), "start": (row.get("start") or {}).get("dateTime"),
        "end": (row.get("end") or {}).get("dateTime"), "all_day": bool(row.get("isAllDay")),
        "location": (row.get("location") or {}).get("displayName"),
        "join_url": (row.get("onlineMeeting") or {}).get("joinUrl"), "url": row.get("webLink"),
    }


class OutlookCalendarConnector(CalendarConnector, GraphDeltaConnector):
    info = SignalInfo(
        id="outlook_calendar", name="Outlook Calendar", category="calendar", provider="Microsoft", mode=Mode.PUSH,
        connect="oauth", description="New and changed events, and your next meetings", creates="event",
    )
    scopes = [*BASE_SCOPES, "Calendars.Read"]
    create_scope = "Calendars.ReadWrite"  # Microsoft has no smaller permission for this
    change_type = "created,updated,deleted"

    def resource(self, rec):
        return "me/events"

    async def on_connected(self, ctx, conn, rec):
        items = await super().on_connected(ctx, conn, rec)
        await self.refresh_upcoming(ctx, rec)
        return items

    async def sync(self, ctx, conn, rec):
        items = await super().sync(ctx, conn, rec)
        window_end = parse_iso(rec.cursor.get("windowEnd"))
        if not window_end or window_end - utcnow() < WINDOW_LEFT:
            try:  # the changes until now are in `items`
                await self.initial_sync(ctx, GraphClient(ctx, rec), rec, backfill=False)
            except Exception as e:  # the old window still works, and the next sync tries again
                log.warning("outlook calendar: no new window: %s", e)
        await self.refresh_upcoming(ctx, rec, changed=bool(items) or conn.mode == Mode.PUSH)  # a deletion has no item
        return items

    async def initial_sync(self, ctx, client, rec, backfill):
        now = utcnow()
        rows, link = await client.collect(
            "/me/calendarView/delta",
            params={"startDateTime": to_iso(now - timedelta(days=7)), "endDateTime": to_iso(now + WINDOW)},
            headers={"Prefer": 'odata.maxpagesize=50, outlook.timezone="UTC"'}, max_pages=200,
        )
        rec.cursor.update(deltaLink=link, windowEnd=to_iso(now + WINDOW))
        if not backfill:
            return []
        return [i for r in _newest(rows, "lastModifiedDateTime") if (i := self.to_item(rec.uid, r, backfill=True))]

    async def upcoming(self, ctx, rec, start, end):
        data = await GraphClient(ctx, rec).request(
            "GET", "/me/calendarView",
            params={"startDateTime": to_iso(start), "endDateTime": to_iso(end), "$orderby": "start/dateTime",
                    "$top": str(MAX_EVENTS), "$select": _UPCOMING_SELECT},
            headers={"Prefer": 'outlook.timezone="UTC"'},
        )
        return [
            upcoming_event(**_event(row))
            for row in data.get("value", [])
            if not row.get("isCancelled") and (row.get("responseStatus") or {}).get("response") != "declined"
        ]

    async def create(self, ctx, rec, draft):
        client = GraphClient(ctx, rec)
        body: dict[str, Any] = {
            "subject": draft.title, "transactionId": draft.client_id,
            "attendees": [{"emailAddress": {"address": g}, "type": "required"} for g in draft.guests],
        }
        if draft.location:
            body["location"] = {"displayName": draft.location}
        if draft.notes:
            body["body"] = {"contentType": "text", "content": draft.notes}
        if draft.video:  # Teams for work accounts. Other accounts have another service, or none
            calendar = await client.request("GET", "/me/calendar", params={"$select": "defaultOnlineMeetingProvider"})
            service = calendar.get("defaultOnlineMeetingProvider")
            if service in (None, "unknown"):
                raise AppError(400, "no_video", "This Outlook account cannot add a video call. Switch it off and try again.")
            body |= {"isOnlineMeeting": True, "onlineMeetingProvider": service}

        def at(moment, zone: str) -> dict[str, str]:
            return {"dateTime": moment.astimezone(ZoneInfo(zone)).strftime("%Y-%m-%dT%H:%M:%S"), "timeZone": zone}

        for zone in dict.fromkeys((draft.time_zone, "UTC")):  # invitations show this zone, but Outlook does not know all
            try:
                row = await client.request("POST", "/me/events", headers={"Prefer": 'outlook.timezone="UTC"'},
                                           json={**body, "start": at(draft.start, zone), "end": at(draft.end, zone)})
                return upcoming_event(**_event(row))
            except PermanentError as e:
                if e.status != 400 or zone == "UTC":
                    raise

    def to_item(self, uid, row, backfill=False):
        if "@removed" in row or not row.get("id") or "subject" not in row:
            return None
        organizer = (row.get("organizer") or {}).get("emailAddress") or {}
        return self.event_item(
            uid, **_event(row), description=row.get("bodyPreview"), cancelled=bool(row.get("isCancelled")),
            changed_at=row.get("lastModifiedDateTime") or row.get("createdDateTime"),
            organizer=Actor(name=organizer.get("name"), address=organizer.get("address")), backfill=backfill,
        )
