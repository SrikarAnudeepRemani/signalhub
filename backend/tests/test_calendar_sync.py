"""The saved position of a calendar: it has to be found in calendars of any size, and to stay useful for years."""

from datetime import timedelta

import httpx
import pytest

from app.core.services import pipeline
from app.core.util import parse_iso, to_iso, utcnow
from tests.helpers import items_for, seed_connection

GOOGLE = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
GRAPH = "https://graph.microsoft.com/v1.0"
DELTA = f"{GRAPH}/me/calendarView/delta"


async def test_google_reads_every_page_but_not_the_years_before(ctx, mock_http):
    await seed_connection("u1", "google_calendar")
    starts = []

    def respond(request):
        q = request.url.params
        if "singleEvents" in q:  # the list of next meetings
            return httpx.Response(200, json={"items": []})
        starts.append(parse_iso(q["timeMin"]))
        page = int(q.get("pageToken", 1))
        return httpx.Response(200, json={"items": [], **({"nextPageToken": str(page + 1)} if page < 30 else {"nextSyncToken": "S1"})})

    mock_http.get(GOOGLE).mock(side_effect=respond)
    mock_http.post(f"{GOOGLE}/watch").mock(return_value=httpx.Response(200, json={"resourceId": "r1"}))
    await pipeline.process_event({"type": "connected", "uid": "u1", "signal": "google_calendar"})
    assert (await ctx.vault.load("u1", "google_calendar")).cursor["syncToken"] == "S1"
    assert len(starts) == 30 and min(starts) > utcnow() - timedelta(days=31)


@pytest.mark.parametrize(("days_left", "answer", "link", "days_after"), [
    (300, None, "changes", 300),  # enough left: nothing to do
    (200, 200, "window", 365),    # a new window, and the change that was found before is still captured
    (None, 200, "window", 365),   # connected before the end of the window was remembered
    (200, 500, "changes", 200),   # Microsoft has a problem: go on with the old window
])
async def test_outlook_moves_its_window_on(ctx, mock_http, days_left, answer, link, days_after):
    end = {"windowEnd": to_iso(utcnow() + timedelta(days=days_left))} if days_left else {}
    await seed_connection("u1", "outlook_calendar", cursor={"deltaLink": f"{DELTA}?$deltatoken=old", **end})

    def event(id_, title):
        return {"id": id_, "subject": title, "lastModifiedDateTime": to_iso(utcnow())}

    def respond(request):
        if "endDateTime" not in request.url.params:
            return httpx.Response(200, json={"value": [event("a", "New")], "@odata.deltaLink": f"{DELTA}?$deltatoken=changes"})
        return httpx.Response(answer, json={"value": [event("b", "Was there before")], "@odata.deltaLink": f"{DELTA}?$deltatoken=window"})

    mock_http.get(url__startswith=DELTA).mock(side_effect=respond)
    mock_http.get(f"{GRAPH}/me/calendarView").mock(return_value=httpx.Response(200, json={"value": []}))
    await pipeline.process_event({"type": "webhook", "uid": "u1", "signal": "outlook_calendar"})
    assert [i["title"] for i in await items_for("u1")] == ["New"]
    cursor = (await ctx.vault.load("u1", "outlook_calendar")).cursor
    assert cursor["deltaLink"].endswith(link)
    assert abs(parse_iso(cursor["windowEnd"]) - utcnow() - timedelta(days=days_after)) < timedelta(minutes=1)
