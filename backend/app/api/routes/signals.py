# In simple words: The main addresses that the app calls: connect, disconnect, status, overview, recent items,
# search and create event.

"""Signal status board + connect / complete / sync / disconnect, and the captured-items feed."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Body, Depends, Query, Response

from app.core.auth import Principal, app_user
from app.core.context import get_ctx
from app.core.errors import AppError
from app.core.models import ConnectStart, EventDraft, Model
from app.core.services import connections, events, items
from app.core.services.catalog import catalog
from app.core.services.overview import overview

router = APIRouter(tags=["signals"])


class ConnectBody(Model):
    return_to: str | None = None
    create: bool = False  # also ask for the permission to add events


class EventBody(EventDraft):
    signal: str | None = None  # not needed when only one calendar is connected


@router.get("/v1/catalog")
async def get_catalog(response: Response):
    """All signals, their groups and connect pages, and the limits of this server. Public: it says nothing about users."""
    response.headers["Cache-Control"] = "public, max-age=300"
    return catalog(get_ctx().settings)


@router.get("/v1/signals")
async def list_signals(p: Principal = Depends(app_user)):
    return {"signals": await connections.list_status(p.uid)}


@router.post("/v1/connections/{signal}/connect", response_model=ConnectStart, response_model_exclude_none=True)
async def connect(signal: str, body: ConnectBody | None = None, p: Principal = Depends(app_user)):
    sid = connections.parse_signal(signal)
    body = body or ConnectBody()
    return await connections.begin_connect(p.uid, sid, body.return_to, surface="app", create=body.create)


@router.post("/v1/connections/{signal}/complete")
async def complete(signal: str, payload: dict[str, Any] = Body(default_factory=dict), p: Principal = Depends(app_user)):
    sid = connections.parse_signal(signal)
    return await connections.complete_form(p.uid, sid, payload, surface="app")


@router.post("/v1/connections/{signal}/sync", status_code=202)
async def sync_now(signal: str, p: Principal = Depends(app_user)):
    await connections.request_sync(p.uid, connections.parse_signal(signal))
    return {"queued": True}


@router.delete("/v1/connections/{signal}")
async def disconnect(signal: str, purge: bool = False, p: Principal = Depends(app_user)):
    return await connections.disconnect(p.uid, connections.parse_signal(signal), purge=purge, surface="app")


@router.get("/v1/overview")
async def get_overview(tz: str | None = Query(default=None, max_length=64), p: Principal = Depends(app_user)):
    """Key numbers, activity per hour and per day, next meetings and a one-line summary of today."""
    return await overview(p.uid, tz)


@router.post("/v1/events", status_code=201)
async def create_event(body: EventBody, p: Principal = Depends(app_user)):
    """Add an event to the person's own calendar. It then arrives in the feed like every other event."""
    if body.guests and p.via == "pat":  # see the create_event tool in mcp_server.py
        raise AppError(403, "guests_need_app", "Guests can only be invited in the SignalHub app.")
    sid = connections.parse_signal(body.signal) if body.signal else None
    draft = EventDraft.model_validate(body.model_dump(exclude={"signal"}))
    return await events.create_event(p.uid, draft, sid, surface="app")


@router.get("/v1/items")
async def list_items(
    signal: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    before: datetime | None = None,
    p: Principal = Depends(app_user),
):
    sid = connections.parse_signal(signal) if signal else None
    return {"items": await items.recent(p.uid, sid, limit, before)}


@router.get("/v1/items/search")
async def search_items(
    q: str = Query(min_length=1, max_length=200),
    signal: str | None = None,
    limit: int = Query(default=20, ge=1, le=100),
    p: Principal = Depends(app_user),
):
    sid = connections.parse_signal(signal) if signal else None
    return {"items": await items.search(p.uid, q, sid, limit)}
