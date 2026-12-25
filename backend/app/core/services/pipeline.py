# In simple words: The heart of SignalHub. It takes one event from the queue, asks the connector for the new
# items, saves the items, and only then saves the position. So if something fails, we read the same items again
# and lose nothing.

"""Ingestion pipeline (runs in the worker): event -> connector -> normalize -> idempotent save -> stats.

Retries: raising lets Pub/Sub redeliver (exponential backoff, dead-letter after 5 attempts).
Permanent problems (revoked consent) mark the connection as `error` and the event is acked.
"""

from __future__ import annotations

import asyncio
import copy
import logging
from datetime import timedelta
from typing import Any

import httpx

from app.connectors.registry import get_connector
from app.core.context import AppContext, get_ctx
from app.core.errors import PermanentError, ReauthRequired, TransientError
from app.core.logging import log_extra
from app.core.models import MUTABLE_KINDS, CapturedItem, Connection, ConnectionStatus
from app.core.util import utcnow

log = logging.getLogger(__name__)
_EWMA_ALPHA = 0.3
SYNC_STAMP_EVERY = timedelta(minutes=5)  # how fresh "last checked" is kept when nothing new arrives


async def process_event(event: dict[str, Any]) -> None:
    ctx = get_ctx()
    etype, uid, signal = event.get("type"), event.get("uid"), event.get("signal")
    if not uid or not signal:
        log.warning("event without uid/signal dropped", **log_extra(event_type=etype))
        return
    doc = await ctx.store.get_connection(uid, signal)
    if not doc or doc.get("status") != ConnectionStatus.CONNECTED.value:
        log.info("event for inactive connection dropped", **log_extra(uid=uid, signal=signal, event_type=etype))
        return
    conn = Connection.model_validate(doc)
    rec = await ctx.vault.load(uid, signal)
    if rec is None:
        await ctx.store.put_connection(uid, signal, {"status": "error", "lastError": "Credentials missing - reconnect"})
        return

    connector = get_connector(signal)
    before = copy.deepcopy((rec.cursor, rec.subscription))
    try:
        if etype == "connected":
            items = await connector.on_connected(ctx, conn, rec)
        elif etype == "renew":
            await connector.renew(ctx, conn, rec, force=bool((event.get("payload") or {}).get("force")))
            await ctx.vault.save_state(rec)
            items = await connector.sync(ctx, conn, rec)  # catch anything that arrived between subscriptions
        else:
            items = await connector.handle(ctx, conn, rec, event)
        # Items first, then the position. If saving fails, the next delivery has to find the same items again
        new_items = await save_items(ctx, uid, items)
        if (rec.cursor, rec.subscription) != before:  # idle polls change nothing: skip the write
            await ctx.vault.save_state(rec)
    except ReauthRequired as e:
        log.warning("reauth required", **log_extra(uid=uid, signal=signal, error=str(e)))
        await ctx.store.put_connection(uid, signal, {"status": "error", "lastError": f"Reconnect required: {e}"})
        return
    except PermanentError as e:
        log.warning("permanent provider error", **log_extra(uid=uid, signal=signal, error=str(e)))
        await ctx.store.put_connection(uid, signal, {"lastError": f"Provider error {e}"[:300]})
        return
    except (TransientError, httpx.TransportError) as e:
        await ctx.store.put_connection(uid, signal, {"lastError": f"Temporary problem, retrying: {e}"[:300]})
        raise
    except Exception as e:
        log.exception("event processing failed", **log_extra(uid=uid, signal=signal, event_type=etype))
        await ctx.store.put_connection(uid, signal, {"lastError": f"{type(e).__name__}: {e}"[:300]})
        raise

    await update_stats(ctx, doc, uid, signal, new_items)
    if new_items:
        log.info(
            "captured items",
            **log_extra(uid=uid, signal=signal, count=len(new_items),
                        latency_ms=[i.latency_ms for i in new_items if i.latency_ms is not None][:10]),
        )
        from app.core.services.fanout import fanout

        await fanout(ctx, uid, new_items)


async def save_items(ctx: AppContext, uid: str, items: list[CapturedItem]) -> list[CapturedItem]:
    if not items:
        return []
    unique = list({i.id: i for i in items}.values())
    keep = timedelta(days=ctx.settings.item_retention_days)  # Firestore deletes an item once `expireAt` has passed
    created = await asyncio.gather(*(
        ctx.store.save_item(uid, i.id, i.to_doc() | {"expireAt": i.captured_at + keep}, mutable=i.kind in MUTABLE_KINDS)
        for i in unique
    ))
    return [i for i, is_new in zip(unique, created, strict=True) if is_new]


async def update_stats(ctx: AppContext, doc: dict, uid: str, signal: str, new_items: list[CapturedItem]) -> None:
    now = utcnow()
    last = doc.get("lastSyncAt")
    if not new_items and not doc.get("lastError") and last and now - last < SYNC_STAMP_EVERY:
        return  # nothing new and recently stamped: skip the write (idle polls are most of the traffic)
    patch: dict[str, Any] = {"lastSyncAt": now, "lastError": None}
    if new_items:
        patch["itemCount"] = int(doc.get("itemCount") or 0) + len(new_items)
        patch["lastEventAt"] = max(i.occurred_at for i in new_items)
        live = [i.latency_ms for i in new_items if not i.backfill and i.latency_ms is not None]
        if live:
            avg = sum(live) / len(live)
            prev = doc.get("avgLatencyMs")
            patch["avgLatencyMs"] = int(avg if prev is None else prev * (1 - _EWMA_ALPHA) + avg * _EWMA_ALPHA)
    await ctx.store.put_connection(uid, signal, patch)


async def run_poll_job() -> int:
    """Cloud Scheduler (every minute): fan out one poll event per due connection."""
    ctx = get_ctx()
    now = utcnow()
    # The job can start late. Without half a minute of slack, the next one on time would skip the check.
    nxt = now + timedelta(seconds=max(30, ctx.settings.poll_interval_seconds - 30))
    due = await ctx.store.due_poll_connections(now)
    for c in due:
        await ctx.store.put_connection(c["userId"], c["signal"], {"nextPollAt": nxt})
        await ctx.bus.publish({"type": "poll", "uid": c["userId"], "signal": c["signal"]})
    return len(due)


async def run_renew_job() -> int:
    """Cloud Scheduler (every 15 min): renew Graph subscriptions / Google channels expiring soon."""
    ctx = get_ctx()
    before = utcnow() + timedelta(minutes=ctx.settings.renew_window_minutes)
    rows = await ctx.store.expiring_connections(before)
    for c in rows:
        await ctx.bus.publish({"type": "renew", "uid": c["userId"], "signal": c["signal"]})
    return len(rows)
