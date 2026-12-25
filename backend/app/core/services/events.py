# In simple words: Creates events in the user's own Google or Outlook calendar. It checks the title, times and
# guests first. If the same request is sent twice, only one event is made.

"""Create calendar events, the same way for the app and for AI assistants.

The event goes into the person's own calendar at Google or Microsoft. Nothing is stored here: it comes back through
the normal capture, like every other event.
"""

from __future__ import annotations

import logging
import re
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx

from app.connectors.registry import SIGNALS, get_connector
from app.core.context import get_ctx
from app.core.errors import AppError, PermanentError, ReauthRequired, TransientError
from app.core.models import ConnectionStatus, EventDraft
from app.core.services import connections
from app.core.services.users import audit
from app.core.util import sha1_hex, utcnow

log = logging.getLogger(__name__)

MAX_GUESTS = 20
_ADDRESS = re.compile(r"[^@\s,;<>\"]+@[^@\s,;<>\"]+\.[^@\s,;<>\"]+")


def _sign_in_again(name: str) -> AppError:
    return AppError(409, "sign_in_again", f"{name} needs you to sign in again. Reconnect it on the Signals page.")


async def choose_calendar(uid: str, signal: str | None = None) -> dict[str, Any]:
    """The status of the calendar to use: the one that was asked for, or else the only one that is connected."""
    rows = [r for r in await connections.list_status(uid) if SIGNALS[r["signal"]].creates == "event"]
    every = " or ".join(r["name"] for r in rows)
    if signal:
        row = next((r for r in rows if r["signal"] == signal), None)
        if not row:
            raise AppError(400, "not_a_calendar", f"Events can be created in {every}.")
        if row["status"] == ConnectionStatus.ERROR.value:
            raise _sign_in_again(row["name"])
        if row["status"] != ConnectionStatus.CONNECTED.value:
            raise AppError(409, "not_connected", f"{row['name']} is not connected. Connect it first.")
        return row
    connected = [r for r in rows if r["status"] == ConnectionStatus.CONNECTED.value]
    if not connected:
        if expired := next((r for r in rows if r["status"] == ConnectionStatus.ERROR.value), None):
            raise _sign_in_again(expired["name"])
        raise AppError(409, "not_connected", f"No calendar is connected. Connect {every} first.")
    found = [r for r in connected if r.get("canCreate")] or connected
    if len(found) > 1:
        raise AppError(400, "which_calendar", f"Which calendar should it be: {' or '.join(r['name'] for r in found)}?")
    return found[0]


def _text(value: str | None, name: str, limit: int) -> str | None:
    value = (value or "").strip()
    if len(value) > limit:
        raise AppError(400, "too_long", f"The {name} is too long. Use at most {limit} characters.")
    return value or None


def _checked(uid: str, draft: EventDraft) -> EventDraft:
    title = _text(draft.title, "title", 250)
    if not title:
        raise AppError(400, "no_title", "Give the event a title.")
    if draft.end <= draft.start:
        raise AppError(400, "bad_times", "The end has to be after the start.")
    if draft.end <= utcnow():
        raise AppError(400, "in_the_past", "That time is already over. Check the date.")
    try:
        ZoneInfo(draft.time_zone)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        raise AppError(400, "bad_time_zone", f"Unknown time zone '{draft.time_zone}'. Use a name such as "
                       "America/Chicago.") from None
    guests = list({g.strip().lower(): g.strip() for g in draft.guests if g.strip()}.values())
    if wrong := next((g for g in guests if not _ADDRESS.fullmatch(g)), None):
        raise AppError(400, "bad_guest", f"“{wrong[:80]}” is not an email address.")
    if len(guests) > MAX_GUESTS:
        raise AppError(400, "too_many_guests", f"At most {MAX_GUESTS} guests can be invited at once.")
    clean = draft.model_copy(update={
        "title": title, "guests": guests, "location": _text(draft.location, "place", 500), "notes": _text(draft.notes, "note", 8000),
    })
    # The same form sent twice is one event. A form that was changed in between is a new one
    content = clean.model_dump_json(exclude={"client_id"})
    return clean.model_copy(update={"client_id": sha1_hex(f"{uid}|{draft.client_id}|{content}")})


async def create_event(uid: str, draft: EventDraft, signal: str | None = None, surface: str = "api") -> dict[str, Any]:
    ctx = get_ctx()
    row = await choose_calendar(uid, signal)
    signal, name = row["signal"], row["name"]
    if not row.get("canCreate"):
        raise AppError(403, "permission_needed", f"SignalHub may only read your {name} so far. Allow it to add events first.")
    draft = _checked(uid, draft)
    rec = await ctx.vault.load(uid, signal)
    if rec is None:
        raise _sign_in_again(name)
    try:
        event = await get_connector(signal).create(ctx, rec, draft)
    except ReauthRequired as e:
        await ctx.store.put_connection(
            uid, signal, {"status": ConnectionStatus.ERROR.value, "lastError": f"Reconnect required: {e}"})
        raise _sign_in_again(name) from e
    except PermanentError as e:
        log.warning("event refused by %s: %s", signal, e.status)
        if e.status == 409:
            raise AppError(409, "already_created", f"This event is already in your {name}.") from e
        raise AppError(400, "refused", f"{name} did not accept the event: {e.reason}") from e
    except (TransientError, httpx.TransportError) as e:
        log.warning("event not created in %s: %s", signal, type(e).__name__)
        raise AppError(503, "try_again", f"{name} did not answer. Try again: it will not be created twice.") from e
    await audit(uid, "create_event", signal, surface, guests=len(draft.guests))  # no title and no addresses
    try:
        await connections.request_sync(uid, signal)  # also when this calendar is only checked every minute
    except Exception:
        log.exception("sync after creating an event failed")  # the event exists, and the next sync finds it
    return {**(event or {}), "signal": signal}
