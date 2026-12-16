"""Overview numbers (app, Teams bot, MCP), next meetings from both calendars, and the one-line summary."""

from collections import Counter
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import httpx

from app.api import teams_bot
from app.core.models import Actor, Kind, make_item
from app.core.services import overview as ov
from app.core.services import pipeline
from app.core.signals import SignalId
from app.core.util import to_iso, utcnow
from tests.conftest import auth
from tests.helpers import items_for, seed_connection

CHICAGO = ZoneInfo("America/Chicago")
NOW = datetime(2026, 12, 16, 4, 30, tzinfo=UTC)  # 10:30 PM on December 15 in Chicago


def freeze(monkeypatch, now=NOW):
    monkeypatch.setattr(ov, "utcnow", lambda: now)


async def add(ctx, signal: SignalId, kind: Kind, at: datetime, latency: int | None = None, n: int = 1):
    for i in range(n):
        item = make_item(user_id="u1", signal=signal, kind=kind, external_id=f"{at.isoformat()}{i}", title="t",
                         occurred_at=at, actor=Actor(name="A"))
        doc = item.to_doc() | {"latencyMs": latency}
        await ctx.store.save_item("u1", item.id, doc, mutable=False)


async def test_days_follow_the_users_time_zone(ctx, monkeypatch):
    freeze(monkeypatch)
    await add(ctx, SignalId.SLACK, Kind.MESSAGE, NOW - timedelta(minutes=5), latency=1300, n=2)
    await add(ctx, SignalId.OUTLOOK_MAIL, Kind.EMAIL, NOW - timedelta(hours=1), latency=14000)
    await add(ctx, SignalId.SIRI, Kind.VOICE_NOTE, datetime(2026, 12, 15, 5, 30, tzinfo=UTC))  # 11:30 PM the day before
    await add(ctx, SignalId.SLACK, Kind.MESSAGE, NOW - timedelta(days=30))  # outside the week

    o = await ov.overview("u1", "America/Chicago")
    assert o["timezone"] == "America/Chicago"
    assert o["today"] == {"total": 3, "categories": {"messaging": 2, "email": 1}, "signals": {"slack": 2, "outlook_mail": 1}}
    assert [d["total"] for d in o["days"]] == [0, 0, 0, 0, 0, 1, 3]
    assert len(o["hours"]) == 24 and o["hours"][-1]["counts"]["messaging"] == 2 and o["hours"][-2]["counts"]["email"] == 1
    assert o["capture"] == {"typicalMs": 1300, "samples": 3}  # the middle value, so one slow mail does not distort it
    assert o["summary"] == "3 items so far today: 2 messages and 1 email. Slack is the busiest."

    assert (await ov.overview("u1", None))["today"]["total"] == 3  # in UTC all three are on December 16
    for odd in ("Mars/Base", "../etc/passwd", "America"):
        assert (await ov.overview("u1", odd))["timezone"] == "UTC"


async def test_next_meetings_merge_both_calendars(ctx, monkeypatch):
    freeze(monkeypatch)

    def ev(title, start, end, all_day=False, **extra):
        return {"id": title, "title": title, "start": start, "end": end, "allDay": all_day, **extra}

    await ctx.store.put_connection("u1", "google_calendar", {"signal": "google_calendar", "status": "connected", "upcoming": [
        ev("Finished", "2026-12-16T03:00:00.000Z", "2026-12-16T04:00:00.000Z"),
        ev("Holiday", "2026-12-16", "2026-12-17", True),
        ev("Design review", "2026-12-16T15:00:00.000Z", "2026-12-16T16:00:00.000Z", joinUrl="https://meet.test/a"),
        ev("Too far", "2026-12-28T15:00:00.000Z", "2026-12-28T16:00:00.000Z"),
    ]})
    await ctx.store.put_connection("u1", "outlook_calendar", {"signal": "outlook_calendar", "status": "connected", "upcoming": [
        ev("design review ", "2026-12-16T15:00:00.000Z", "2026-12-16T16:00:00.000Z"),
        ev("Board call", "2026-12-16T14:00:00.000Z", "2026-12-16T15:00:00.000Z"),
    ]})
    o = await ov.overview("u1", "America/Chicago")
    assert [m["title"] for m in o["upcoming"]] == ["Holiday", "Board call", "Design review"]
    assert o["upcoming"][2]["signal"] == "google_calendar" and o["connected"] == 2
    assert o["summary"] == "Nothing new yet today. 2 signals are listening. Next meeting: Board call tomorrow at 8:00 AM."

    text = teams_bot.render_today(o)
    assert "**Board call** · Wed 16 Dec, 08:00 AM" in text and "[Join](https://meet.test/a)" in text

    await ctx.store.put_connection("u1", "google_calendar", {"status": "disconnected"})
    assert [m["title"] for m in (await ov.overview("u1", "America/Chicago"))["upcoming"]] == ["Board call", "design review "]


def test_summary_without_signals_or_items():
    def text(**k):
        base = {"by_category": Counter(), "by_signal": Counter(), "connected": 0, "meetings": [], "now": NOW, "zone": UTC}
        return ov.summary_text(**base | k)

    assert text().startswith("No signals are connected yet")
    assert text(connected=1) == "Nothing new yet today. 1 signal is listening."
    tie = Counter(slack=1, siri=1)
    assert text(connected=2, by_category=Counter(messaging=1, voice=1), by_signal=tie) == (
        "2 items so far today: 1 message and 1 call or note.")


async def test_overview_endpoint_reports_problems(client, ctx):
    assert (await client.get("/v1/overview")).status_code == 401
    await ctx.store.put_connection("u1", "slack", {"signal": "slack", "status": "error", "lastError": "Reconnect required"})
    await ctx.store.put_connection("u1", "apple_mail", {"signal": "apple_mail", "status": "pending"})
    o = (await client.get("/v1/overview", params={"tz": "America/Chicago"}, headers=auth())).json()
    assert o["attention"] == [{"signal": "slack", "name": "Slack", "reason": "Reconnect required"}]
    assert o["connected"] == 0 and o["total"] == 8 and o["capture"]["typicalMs"] is None


async def test_google_keeps_the_next_meetings(ctx, mock_http):
    await seed_connection("u1", SignalId.GOOGLE_CALENDAR, cursor={"syncToken": "S1"})
    start = utcnow() + timedelta(hours=2)
    timed = {"start": {"dateTime": start.astimezone(CHICAGO).isoformat()},
             "end": {"dateTime": (start + timedelta(hours=1)).astimezone(CHICAGO).isoformat()}}
    expanded = {"items": [
        {"id": "weekly_1", "summary": "Weekly sync", "status": "confirmed", "hangoutLink": "https://meet.google.com/x", **timed},
        {"id": "no", "summary": "Declined", "attendees": [{"self": True, "responseStatus": "declined"}], **timed},
        {"id": "day", "summary": "Holiday", "start": {"date": "2026-12-25"}, "end": {"date": "2026-12-26"}},
    ]}
    changed = {"items": [{"id": "weekly", "summary": "Weekly sync", "status": "confirmed", "updated": to_iso(utcnow()),
                          "recurrence": ["RRULE:FREQ=WEEKLY"], **timed}], "nextSyncToken": "S2"}

    def respond(request):
        return httpx.Response(200, json=expanded if "singleEvents" in request.url.params else changed)

    mock_http.get("https://www.googleapis.com/calendar/v3/calendars/primary/events").mock(side_effect=respond)
    await pipeline.process_event({"type": "webhook", "uid": "u1", "signal": "google_calendar"})
    up = (await ctx.store.get_connection("u1", "google_calendar"))["upcoming"]
    assert [(e["title"], e["allDay"]) for e in up] == [("Weekly sync", False), ("Holiday", True)]
    assert up[0]["start"] == to_iso(start) and up[0]["joinUrl"] == "https://meet.google.com/x" and up[1]["start"] == "2026-12-25"
    assert len(await items_for("u1")) == 1  # the series is one item in the feed, not one per week


async def test_outlook_keeps_the_next_meetings(ctx, mock_http):
    delta = "https://graph.microsoft.com/v1.0/me/calendarView/delta?$deltatoken=A"
    await seed_connection("u1", SignalId.OUTLOOK_CALENDAR, cursor={"deltaLink": delta})
    mock_http.get(delta).mock(return_value=httpx.Response(200, json={"value": [], "@odata.deltaLink": delta}))
    mock_http.get("https://graph.microsoft.com/v1.0/me/calendarView").mock(return_value=httpx.Response(200, json={"value": [
        {"id": "a", "subject": "Board call", "start": {"dateTime": "2026-12-16T14:00:00.0000000"},
         "end": {"dateTime": "2026-12-16T15:00:00.0000000"}, "onlineMeeting": {"joinUrl": "https://teams.test/j"}},
        {"id": "b", "subject": "Cancelled", "isCancelled": True, "start": {"dateTime": "2026-12-16T14:00:00"},
         "end": {"dateTime": "2026-12-16T15:00:00"}},
        {"id": "c", "subject": "Offsite", "isAllDay": True, "start": {"dateTime": "2026-12-18T00:00:00.0000000"},
         "end": {"dateTime": "2026-12-19T00:00:00.0000000"}},
    ]}))
    await pipeline.process_event({"type": "webhook", "uid": "u1", "signal": "outlook_calendar"})
    up = (await ctx.store.get_connection("u1", "outlook_calendar"))["upcoming"]
    assert [(e["title"], e["start"], e["joinUrl"]) for e in up] == [
        ("Board call", "2026-12-16T14:00:00.000Z", "https://teams.test/j"), ("Offsite", "2026-12-18", None)]


async def test_failed_meeting_list_does_not_stop_capture(ctx, mock_http):
    await seed_connection("u1", SignalId.GOOGLE_CALENDAR, cursor={"syncToken": "S1"})

    def respond(request):
        if "singleEvents" in request.url.params:
            return httpx.Response(500)
        return httpx.Response(200, json={"nextSyncToken": "S2", "items": [
            {"id": "e1", "summary": "Review", "status": "confirmed", "updated": to_iso(utcnow()),
             "start": {"date": "2026-12-20"}, "end": {"date": "2026-12-21"}}]})

    mock_http.get("https://www.googleapis.com/calendar/v3/calendars/primary/events").mock(side_effect=respond)
    await pipeline.process_event({"type": "webhook", "uid": "u1", "signal": "google_calendar"})
    assert [i["title"] for i in await items_for("u1")] == ["Review"]


async def test_bot_today_and_notify_switch(ctx, monkeypatch):
    sent = []

    async def found(_ctx):
        return "u1", "me@contoso.com"

    async def send(text):
        sent.append(text)

    monkeypatch.setattr(teams_bot, "_resolve_user", found)

    async def say(text):
        activity = SimpleNamespace(text=text, conversation=SimpleNamespace(id="c1"), service_url="https://svc",
                                   entities=[SimpleNamespace(type="clientInfo", timezone="America/Chicago")])
        await teams_bot.handle_message(SimpleNamespace(activity=activity, send=send))
        return sent[-1]

    assert "No signals are connected yet" in await say("today")
    assert "**off**" in await say("notify off")
    await say("status")  # other commands must not switch it back on
    assert (await ctx.store.get_teams_ref("u1"))["notify"] is False
    assert "**on**" in await say("notify on")
