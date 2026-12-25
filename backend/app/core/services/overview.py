# In simple words: Makes the numbers for the Overview page: the last 24 hours, the last 7 days and the next
# meetings. It counts the saved items each time, so the numbers always match the feed.

"""What the Overview page shows, also used by the Teams bot (`today`) and MCP (`get_overview`).

Every number is computed from stored items on request. There are no separate counters that could drift.
"""

from __future__ import annotations

import asyncio
import statistics
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.connectors.registry import SIGNALS, signal_name
from app.core.context import get_ctx
from app.core.models import ConnectionStatus
from app.core.signals import CATEGORIES
from app.core.util import ensure_utc, parse_iso, to_iso, utcnow

HOURS, DAYS = 24, 7
MAX_ITEMS = 1000  # one week for one person; above this the answer says it is capped
MAX_UPCOMING = 6


def _zone(name: str | None) -> tuple[ZoneInfo | Any, str]:
    try:
        return (ZoneInfo(name), name) if name else (UTC, "UTC")
    except (ZoneInfoNotFoundError, ValueError, OSError):  # OSError: a folder name such as "America"
        return UTC, "UTC"


def _buckets(starts: list[datetime]) -> list[dict[str, Any]]:
    return [{"start": to_iso(s), "total": 0, "counts": dict.fromkeys(CATEGORIES, 0)} for s in starts]


def _add(buckets: list[dict[str, Any]], index: int, category: str) -> None:
    if 0 <= index < len(buckets) and category in buckets[index]["counts"]:
        buckets[index]["counts"][category] += 1
        buckets[index]["total"] += 1


def next_meetings(conns: list[dict[str, Any]], now: datetime, zone, limit: int = MAX_UPCOMING) -> list[dict[str, Any]]:
    """All calendars merged, finished meetings removed, the same meeting in two calendars shown once."""
    today, horizon = now.astimezone(zone).date(), now + timedelta(days=DAYS)
    found: list[tuple[datetime, dict[str, Any]]] = []
    for c in conns:
        if c.get("status") != ConnectionStatus.CONNECTED.value:
            continue
        for e in c.get("upcoming") or []:
            if e.get("allDay"):
                first, last = date.fromisoformat(e["start"]), date.fromisoformat(e["end"])  # the end date is exclusive
                if last <= today or first > horizon.astimezone(zone).date():
                    continue
                at = datetime(first.year, first.month, first.day, tzinfo=zone)
            else:
                at, end = parse_iso(e.get("start")), parse_iso(e.get("end"))
                if not at or not end or end <= now or at > horizon:
                    continue
            found.append((at, {**e, "signal": c.get("signal")}))
    found.sort(key=lambda pair: pair[0])
    unique: dict[tuple[str, str], dict[str, Any]] = {}
    for _, e in found:
        unique.setdefault((e["title"].strip().lower(), e["start"]), e)
    return list(unique.values())[:limit]


def _join(parts: list[str]) -> str:
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]


def summary_text(by_category: Counter, by_signal: Counter, connected: int, meetings: list[dict], now: datetime, zone) -> str:
    total = sum(by_category.values())
    if not connected and not total:
        return "No signals are connected yet. Connect the first one to start capturing."
    if total:
        parts = [f"{n} {c.one if n == 1 else c.many}" for c in CATEGORIES.values() if (n := by_category.get(c.id, 0))]
        text = f"{total} item{'' if total == 1 else 's'} so far today: {_join(parts)}."
        if len(by_signal) > 1:
            top, count = by_signal.most_common(1)[0]
            if count > by_signal.most_common(2)[1][1]:
                text += f" {signal_name(top)} is the busiest."
    else:
        text = f"Nothing new yet today. {connected} signal{' is' if connected == 1 else 's are'} listening."
    timed = next((m for m in meetings if not m["allDay"]), None)
    if timed and (at := parse_iso(timed["start"])):
        local = at.astimezone(zone)
        clock = local.strftime("%I:%M %p").lstrip("0")
        days = (local.date() - now.astimezone(zone).date()).days
        when = f"at {clock}" if days <= 0 else f"tomorrow at {clock}" if days == 1 else f"on {local:%A} at {clock}"
        text += f" Next meeting: {timed['title']} {when}." if at > now else f" Happening now: {timed['title']}."
    return text


async def overview(uid: str, tz: str | None = None) -> dict[str, Any]:
    store = get_ctx().store
    zone, zone_name = _zone(tz)
    now = utcnow()
    local = now.astimezone(zone)
    today = local.date()
    # Hours are counted in absolute time and days by local date, so a clock change cannot misplace an item.
    first_hour = local.replace(minute=0, second=0, microsecond=0).astimezone(UTC) - timedelta(hours=HOURS - 1)
    dates = [today - timedelta(days=DAYS - 1 - i) for i in range(DAYS)]
    day_starts = [datetime(d.year, d.month, d.day, tzinfo=zone) for d in dates]

    conns, rows = await asyncio.gather(
        store.list_connections(uid),
        store.list_items(uid, since=min(first_hour, day_starts[0].astimezone(UTC)), limit=MAX_ITEMS),
    )
    hours = _buckets([first_hour + timedelta(hours=i) for i in range(HOURS)])
    days = _buckets(day_starts)
    by_category: Counter = Counter()
    by_signal: Counter = Counter()
    for r in rows:
        at = ensure_utc(r["occurredAt"])
        _add(hours, int((at - first_hour) // timedelta(hours=1)), r["category"])
        on = at.astimezone(zone).date()
        _add(days, (on - dates[0]).days, r["category"])
        if on == today:
            by_category[r["category"]] += 1
            by_signal[r["signal"]] += 1

    live = [r["latencyMs"] for r in rows if r.get("latencyMs") is not None]
    connected = [c for c in conns if c.get("status") == ConnectionStatus.CONNECTED.value]
    attention = [
        {"signal": c["signal"], "name": signal_name(c["signal"]), "reason": c.get("lastError") or "Needs attention"}
        for c in conns
        if c.get("signal") in SIGNALS and c.get("status") != ConnectionStatus.PENDING.value
        and (c.get("status") == ConnectionStatus.ERROR.value or c.get("lastError"))
    ]
    meetings = next_meetings(conns, now, zone)
    return {
        "generatedAt": to_iso(now), "timezone": zone_name,
        "connected": len(connected), "total": len(SIGNALS), "attention": attention,
        "today": {"total": sum(by_category.values()), "categories": dict(by_category), "signals": dict(by_signal)},
        "capture": {"typicalMs": int(statistics.median(live)) if live else None, "samples": len(live)},
        "hours": hours, "days": days, "capped": len(rows) >= MAX_ITEMS,
        "upcoming": meetings, "summary": summary_text(by_category, by_signal, len(connected), meetings, now, zone),
    }
