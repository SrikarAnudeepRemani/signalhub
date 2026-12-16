"""Outlook Mail + Outlook Calendar (Graph change notifications -> delta sync)."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from app.connectors import upcoming
from app.connectors.msgraph import BASE_SCOPES, GraphClient, GraphPushConnector
from app.core.errors import PermanentError
from app.core.models import Actor, Kind, make_item
from app.core.signals import Mode, SignalId
from app.core.util import parse_iso, to_iso, utcnow

_MAIL_SELECT = "id,subject,from,receivedDateTime,bodyPreview,webLink,conversationId,isRead"
_UPCOMING_SELECT = "id,subject,start,end,isAllDay,isCancelled,location,webLink,onlineMeeting,responseStatus"


def fmt_when(dt: datetime | None) -> str:
    return dt.strftime("%a %d %b %H:%M UTC") if dt else "?"


class OutlookMailConnector(GraphPushConnector):
    signal = SignalId.OUTLOOK_MAIL
    scopes = [*BASE_SCOPES, "Mail.Read"]
    resource = "me/mailFolders('Inbox')/messages"
    change_type = "created"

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
        latest = sorted((r for r in rows if "@removed" not in r), key=lambda r: r.get("receivedDateTime") or "", reverse=True)
        return [i for r in latest[:5] if (i := self.to_item(rec.uid, r, backfill=True))]

    def to_item(self, uid: str, row: dict[str, Any], backfill: bool = False):
        if "@removed" in row or not row.get("id") or "subject" not in row:
            return None
        sender = (row.get("from") or {}).get("emailAddress") or {}
        return make_item(
            user_id=uid, signal=self.signal, kind=Kind.EMAIL, external_id=row["id"],
            title=row.get("subject") or "(no subject)", body=row.get("bodyPreview") or "",
            actor=Actor(name=sender.get("name"), address=sender.get("address")),
            occurred_at=parse_iso(row.get("receivedDateTime")), source_url=row.get("webLink"),
            metadata={"conversationId": row.get("conversationId"), "isRead": row.get("isRead")},
            backfill=backfill,
        )


class OutlookCalendarConnector(GraphPushConnector):
    signal = SignalId.OUTLOOK_CALENDAR
    scopes = [*BASE_SCOPES, "Calendars.Read"]
    resource = "me/events"
    change_type = "created,updated,deleted"

    async def on_connected(self, ctx, conn, rec):
        items = await super().on_connected(ctx, conn, rec)
        await self._refresh_upcoming(ctx, rec)
        return items

    async def sync(self, ctx, conn, rec):
        items = await super().sync(ctx, conn, rec)
        if items or conn.mode == Mode.PUSH or upcoming.is_stale(rec):  # push = something changed, maybe a deletion
            await self._refresh_upcoming(ctx, rec)
        return items

    async def _refresh_upcoming(self, ctx, rec):
        client = GraphClient(ctx, rec)

        async def load(start: datetime, end: datetime) -> list[dict[str, Any] | None]:
            data = await client.request(
                "GET", "/me/calendarView",
                params={"startDateTime": to_iso(start), "endDateTime": to_iso(end), "$orderby": "start/dateTime",
                        "$top": str(upcoming.MAX_EVENTS), "$select": _UPCOMING_SELECT},
                headers={"Prefer": 'outlook.timezone="UTC"'},
            )
            return [
                upcoming.event(
                    id=e["id"], title=e.get("subject"), start=(e.get("start") or {}).get("dateTime"),
                    end=(e.get("end") or {}).get("dateTime"), all_day=bool(e.get("isAllDay")),
                    location=(e.get("location") or {}).get("displayName"),
                    join_url=(e.get("onlineMeeting") or {}).get("joinUrl"), url=e.get("webLink"),
                )
                for e in data.get("value", [])
                if not e.get("isCancelled") and (e.get("responseStatus") or {}).get("response") != "declined"
            ]

        await upcoming.refresh(ctx, rec, load)

    async def initial_sync(self, ctx, client, rec, backfill):
        now = utcnow()
        rows, link = await client.collect(
            "/me/calendarView/delta",
            params={"startDateTime": to_iso(now - timedelta(days=7)), "endDateTime": to_iso(now + timedelta(days=60))},
            headers={"Prefer": 'odata.maxpagesize=50, outlook.timezone="UTC"'},
        )
        rec.cursor["deltaLink"] = link
        if not backfill:
            return []
        latest = sorted(
            (r for r in rows if "@removed" not in r), key=lambda r: r.get("lastModifiedDateTime") or "", reverse=True
        )
        return [i for r in latest[:5] if (i := self.to_item(rec.uid, r, backfill=True))]

    def to_item(self, uid: str, row: dict[str, Any], backfill: bool = False):
        if "@removed" in row or not row.get("id") or "subject" not in row:
            return None
        start = parse_iso((row.get("start") or {}).get("dateTime"))
        end = parse_iso((row.get("end") or {}).get("dateTime"))
        location = (row.get("location") or {}).get("displayName") or ""
        organizer = (row.get("organizer") or {}).get("emailAddress") or {}
        body = f"{fmt_when(start)} → {fmt_when(end)}" + (f" · {location}" if location else "")
        if row.get("bodyPreview"):
            body += f"\n{row['bodyPreview']}"
        return make_item(
            user_id=uid, signal=self.signal, kind=Kind.EVENT, external_id=row["id"],
            title=("[Cancelled] " if row.get("isCancelled") else "") + (row.get("subject") or "(no title)"),
            body=body, actor=Actor(name=organizer.get("name"), address=organizer.get("address")),
            occurred_at=parse_iso(row.get("lastModifiedDateTime") or row.get("createdDateTime")),
            source_url=row.get("webLink"),
            metadata={
                "start": to_iso(start) if start else None, "end": to_iso(end) if end else None,
                "location": location or None, "isCancelled": row.get("isCancelled"),
                "isOnlineMeeting": row.get("isOnlineMeeting"),
                "joinUrl": (row.get("onlineMeeting") or {}).get("joinUrl"),
            },
            backfill=backfill,
        )
