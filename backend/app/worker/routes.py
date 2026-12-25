# In simple words: The addresses of the private worker. It receives queued events from Pub/Sub and runs the
# pipeline. A timer also calls it: every minute to check signals without push, and every 15 minutes to renew
# subscriptions.

"""Worker endpoints (private Cloud Run service; only Pub/Sub + Cloud Scheduler can invoke via OIDC)."""

from __future__ import annotations

import base64
import json
import logging

from fastapi import APIRouter, Request, Response

from app.core.services import pipeline

router = APIRouter(tags=["worker"], include_in_schema=False)
log = logging.getLogger(__name__)


@router.post("/pubsub/signal-events")
async def pubsub_push(request: Request):
    envelope = await request.json()
    message = envelope.get("message") or {}
    try:
        event = json.loads(base64.b64decode(message.get("data") or b"e30="))
    except Exception:
        log.error("undecodable pubsub message dropped")
        return Response(status_code=204)
    try:
        await pipeline.process_event(event)
    except Exception:
        # non-2xx -> Pub/Sub redelivers with backoff; dead-letter topic after 5 attempts
        return Response(status_code=500)
    return Response(status_code=204)


@router.post("/jobs/poll")
async def poll_job():
    return {"published": await pipeline.run_poll_job()}


@router.post("/jobs/renew")
async def renew_job():
    return {"published": await pipeline.run_renew_job()}
