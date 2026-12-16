"""Next meetings, shared by Google Calendar and Outlook Calendar.

The provider expands recurring meetings. The list is kept on the connection document, not as captured items:
the app already listens to that document live, and the feed is not flooded with every future occurrence.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from typing import Any

from app.core.context import AppContext
from app.core.util import parse_iso, to_iso, truncate, utcnow
from app.core.vault import SecretRecord

log = logging.getLogger(__name__)

DAYS = 14  # twice what the app shows, because the list is only refreshed on changes and on renewals
MAX_EVENTS = 25
MAX_AGE = timedelta(hours=12)


def event(
    *, id: str, title: str | None, start: str | None, end: str | None, all_day: bool,
    location: str | None = None, join_url: str | None = None, url: str | None = None,
) -> dict[str, Any] | None:
    """Timed events use UTC ISO strings; all-day events keep plain dates, so no time zone can shift them."""
    if not start or not end:
        return None
    if all_day:
        first, last = start[:10], end[:10]
    else:
        s, e = parse_iso(start), parse_iso(end)
        if not s or not e:
            return None
        first, last = to_iso(s), to_iso(e)
    return {
        "id": id, "title": truncate(title or "(no title)", 200), "start": first, "end": last, "allDay": all_day,
        "location": truncate(location, 200) or None, "joinUrl": join_url, "url": url,
    }


def is_stale(rec: SecretRecord) -> bool:
    at = parse_iso(rec.cursor.get("upcomingAt"))
    return at is None or utcnow() - at > MAX_AGE


async def refresh(
    ctx: AppContext, rec: SecretRecord, load: Callable[[datetime, datetime], Awaitable[list[dict[str, Any] | None]]]
) -> None:
    now = utcnow()
    try:
        events = await load(now, now + timedelta(days=DAYS))
    except Exception as e:  # a convenience list: capturing changes must not depend on it
        log.warning("upcoming events not refreshed: %s", e)
        return
    await ctx.store.put_connection(rec.uid, rec.signal, {"upcoming": [e for e in events if e][:MAX_EVENTS]})
    rec.cursor["upcomingAt"] = to_iso(now)
