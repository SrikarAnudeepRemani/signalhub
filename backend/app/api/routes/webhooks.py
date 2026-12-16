"""Provider webhooks. Each handler: verify -> map to (user, signal) -> publish -> 2xx fast.

Processing happens in the worker (Pub/Sub), keeping us well inside Slack's 3 s and Graph's
latency budgets even on cold starts.
"""

from __future__ import annotations

import json
import logging
import secrets

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse, PlainTextResponse
from slack_sdk.signature import SignatureVerifier

from app.core.context import get_ctx
from app.core.errors import AppError

router = APIRouter(tags=["webhooks"], include_in_schema=False)
log = logging.getLogger(__name__)


def _same(a: str | None, b: str | None) -> bool:
    return bool(a) and bool(b) and secrets.compare_digest(a, b)


# ---------------------------------------------------------------- Slack Events API
@router.post("/webhooks/slack")
async def slack_events(request: Request):
    ctx = get_ctx()
    if not ctx.settings.slack_signing_secret:
        raise AppError(503, "not_configured", "Slack is not configured")
    raw = await request.body()
    if not SignatureVerifier(ctx.settings.slack_signing_secret).is_valid_request(raw, dict(request.headers)):
        raise AppError(401, "bad_signature", "Invalid Slack signature")
    payload = json.loads(raw)
    if payload.get("type") == "url_verification":
        return JSONResponse({"challenge": payload.get("challenge")})
    if payload.get("type") != "event_callback":
        return JSONResponse({"ok": True})
    team = payload.get("team_id")
    for auth in (payload.get("authorizations") or [])[:10]:
        route = await ctx.store.get_route(f"slack:{auth.get('team_id') or team}:{auth.get('user_id')}")
        if route:
            await ctx.bus.publish({
                "type": "webhook", "uid": route["uid"], "signal": "slack",
                "payload": {"event": payload.get("event"), "team_id": team, "event_id": payload.get("event_id")},
            })
    return JSONResponse({"ok": True})


# ---------------------------------------------------------------- Microsoft Graph
async def _graph_routes(payload: dict):
    ctx = get_ctx()
    for n in payload.get("value", []):
        route = await ctx.store.get_route(f"graph:{n.get('subscriptionId')}")
        if not route or not _same(route.get("clientState"), n.get("clientState")):
            log.warning("graph notification with unknown subscription / bad clientState ignored")
            continue
        yield n, route


@router.post("/webhooks/graph")
async def graph_notifications(request: Request, validationToken: str | None = None):  # noqa: N803
    if validationToken is not None:  # subscription validation handshake (must echo within 10 s)
        return PlainTextResponse(validationToken)
    ctx = get_ctx()
    changed: dict[tuple[str, str], list[str]] = {}
    async for n, route in _graph_routes(await request.json()):
        changed.setdefault((route["uid"], route["signal"]), []).append(str(n.get("resource") or ""))
    for (uid, signal), resources in changed.items():  # one event per signal covers the whole batch
        await ctx.bus.publish({"type": "webhook", "uid": uid, "signal": signal, "payload": {"resources": resources}})
    return Response(status_code=202)


@router.post("/webhooks/graph/lifecycle")
async def graph_lifecycle(request: Request, validationToken: str | None = None):  # noqa: N803
    if validationToken is not None:
        return PlainTextResponse(validationToken)
    ctx = get_ctx()
    async for n, route in _graph_routes(await request.json()):
        event = n.get("lifecycleEvent")
        base = {"uid": route["uid"], "signal": route["signal"]}
        if event in ("reauthorizationRequired", "subscriptionRemoved"):
            await ctx.bus.publish({**base, "type": "renew", "payload": {"force": event == "subscriptionRemoved"}})
        elif event == "missed":
            await ctx.bus.publish({**base, "type": "webhook"})
    return Response(status_code=202)


# ---------------------------------------------------------------- Google Calendar push
@router.post("/webhooks/google-calendar")
async def google_calendar(request: Request):
    ctx = get_ctx()
    h = request.headers
    channel, state = h.get("x-goog-channel-id"), h.get("x-goog-resource-state")
    route = await ctx.store.get_route(f"gcal:{channel}") if channel else None
    if not route or not _same(route.get("token"), h.get("x-goog-channel-token")):
        return Response(status_code=204)  # unknown/stale channel: ack and ignore
    if state != "sync":  # "sync" = channel created; "exists" = something changed
        await ctx.bus.publish({"type": "webhook", "uid": route["uid"], "signal": route["signal"]})
    return Response(status_code=204)
