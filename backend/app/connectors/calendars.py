# In simple words: The code that Google Calendar and Outlook Calendar share: it turns an event into a captured
# item and keeps the list of next meetings.

"""What every calendar signal shares: how an event becomes an item, and the list of next meetings.

The next meetings are kept on the connection document, not as captured items: the app already listens to that
document live, and the feed is not flooded with every future occurrence. The provider expands recurring meetings.
"""

from __future__ import annotations

import logging
from abc import abstractmethod
from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING, Any

from app.connectors.base import Connector
from app.core.errors import AppError
from app.core.models import Actor, CapturedItem, EventDraft, Kind
from app.core.util import parse_iso, to_iso, truncate, utcnow
from app.core.vault import SecretRecord

if TYPE_CHECKING:
    from app.core.context import AppContext

log = logging.getLogger(__name__)

DAYS = 14  # twice what the app shows, because the list is only refreshed on changes and on renewals
MAX_EVENTS = 25
MAX_AGE = timedelta(hours=12)


def span(start: str | None, end: str | None, all_day: bool) -> tuple[str, str] | None:
    """Timed events use UTC ISO strings; all-day events keep plain dates, so no time zone can shift them."""
    if not start or not end:
        return None
    if all_day:
        return start[:10], end[:10]
    first, last = parse_iso(start), parse_iso(end)
    return (to_iso(first), to_iso(last)) if first and last else None


def when(start: str, end: str) -> str:
    """The time as text, for chat messages, assistants and search. The app formats it in the user's time zone."""
    if len(start) > 10:
        return " → ".join(f"{parse_iso(t):%a %d %b %H:%M} UTC" for t in (start, end))
    first, last = date.fromisoformat(start), date.fromisoformat(end) - timedelta(days=1)  # the end date is exclusive
    return f"{first:%a %d %b}{f' → {last:%a %d %b}' if last > first else ''}, all day"


def upcoming_event(
    *, id: str, title: str | None, start: str | None, end: str | None, all_day: bool,
    location: str | None = None, join_url: str | None = None, url: str | None = None,
) -> dict[str, Any] | None:
    times = span(start, end, all_day)
    if not times:
        return None
    return {
        "id": id, "title": truncate(title or "(no title)", 200), "start": times[0], "end": times[1], "allDay": all_day,
        "location": truncate(location, 200) or None, "joinUrl": join_url, "url": url,
    }


class CalendarConnector(Connector):
    @abstractmethod
    async def upcoming(
        self, ctx: AppContext, rec: SecretRecord, start: datetime, end: datetime
    ) -> list[dict[str, Any] | None]:
        """Events between two moments, soonest first, as `upcoming_event()` values. Leave out declined ones."""

    async def create(self, ctx: AppContext, rec: SecretRecord, draft: EventDraft) -> dict[str, Any] | None:
        """Add an event to the person's main calendar. Returns it as an `upcoming_event()` value.

        `draft.client_id` goes to the provider, so that a request that is sent again does not create a second event.
        """
        raise AppError(400, "unsupported", f"Events cannot be created in {self.info.name}")

    async def refresh_upcoming(self, ctx: AppContext, rec: SecretRecord, changed: bool = True) -> None:
        now = utcnow()
        read_at = parse_iso(rec.cursor.get("upcomingAt"))
        if not changed and read_at and now - read_at < MAX_AGE:
            return
        try:
            events = await self.upcoming(ctx, rec, now, now + timedelta(days=DAYS))
        except Exception as e:  # a convenience list: capturing changes must not depend on it
            log.warning("%s: upcoming events not refreshed: %s", self.info.id, e)
            return
        await ctx.store.put_connection(rec.uid, rec.signal, {"upcoming": [e for e in events if e][:MAX_EVENTS]})
        rec.cursor["upcomingAt"] = to_iso(now)

    def event_item(
        self, uid: str, *, id: str, title: str | None, start: str | None, end: str | None, all_day: bool,
        changed_at: str | None, organizer: Actor, location: str | None = None, description: str | None = None,
        join_url: str | None = None, url: str | None = None, cancelled: bool = False, backfill: bool = False,
    ) -> CapturedItem:
        times = span(start, end, all_day)
        first_line = " · ".join(p for p in (when(*times) if times else "No time given", location) if p)
        return self.item(
            uid, kind=Kind.EVENT, external_id=id, title=("[Cancelled] " if cancelled else "") + (title or "(no title)"),
            # The app shows time and place from the metadata, and the text from the second line on
            body=f"{first_line}\n{description}" if description else first_line,
            actor=organizer, occurred_at=parse_iso(changed_at), source_url=url, backfill=backfill,
            metadata={"start": times[0] if times else None, "end": times[1] if times else None,
                      "location": location or None, "joinUrl": join_url},
        )
