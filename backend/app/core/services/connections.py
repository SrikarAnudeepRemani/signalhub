# In simple words: Connect, disconnect and status for every signal. The app, the Teams bot and the AI tools all
# use this same code. Disconnect also deletes the stored tokens.

"""Connect / disconnect orchestration, shared by every surface (REST, Teams bot, MCP)."""

from __future__ import annotations

import logging
import re
from typing import Any

from app.connectors.oauth import consume_state
from app.connectors.registry import SIGNALS, get_connector
from app.core.context import get_ctx
from app.core.errors import AppError
from app.core.models import Connection, ConnectionStatus, ConnectStart, Mode
from app.core.services.users import audit
from app.core.util import utcnow
from app.core.vault import SecretRecord

log = logging.getLogger(__name__)


def _key(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.lower())


def parse_signal(value: str) -> str:
    """The id of a signal, from its id, its name or one of its other names ("Google Calendar", "gcal")."""
    for signal, info in SIGNALS.items():
        if _key(value) in {_key(v) for v in (signal, info.name, *info.aliases)}:
            return signal
    raise AppError(404, "unknown_signal", f"Unknown signal '{value}'. Use one of: {', '.join(SIGNALS)}")


_STATUS_KEYS = (
    "mode", "status", "accountLabel", "connectedAt", "disconnectedAt", "lastEventAt", "lastSyncAt",
    "itemCount", "avgLatencyMs", "lastError", "notice", "canCreate",
)


async def list_status(uid: str) -> list[dict[str, Any]]:
    docs = {d.get("signal"): d for d in await get_ctx().store.list_connections(uid)}
    out = []
    for signal, info in SIGNALS.items():
        doc = docs.get(signal) or {}
        row: dict[str, Any] = {
            "signal": signal, "name": info.name, "category": info.category, "provider": info.provider,
            "connectKind": info.connect, "description": info.description,
            "mode": info.mode, "status": ConnectionStatus.DISCONNECTED.value, "itemCount": 0,
        }
        row.update({k: doc[k] for k in _STATUS_KEYS if doc.get(k) is not None})
        out.append(row)
    return out


async def get_status(uid: str, signal: str) -> dict[str, Any]:
    return next(r for r in await list_status(uid) if r["signal"] == signal)


async def owns_account(uid: str, provider: str, account_id: str | None) -> bool:
    """Has this user signed in to that account? Sign-up does not check email addresses, so an address proves nothing.

    A sign-in that has to be renewed still counts. Disconnecting deletes what is stored, and with it the proof.
    """
    for signal, info in SIGNALS.items():
        if account_id and info.provider == provider:
            rec = await get_ctx().vault.load(uid, signal)
            if rec and get_connector(signal).account_id(rec) == account_id:
                return True
    return False


async def sign_in_link(uid: str, signal: str, surface: str, create: bool = False) -> str | None:
    """For surfaces that can only show a link (Teams bot, MCP). None = this signal has to be set up in the app."""
    if SIGNALS[signal].connect != "oauth":
        return None
    return (await begin_connect(uid, signal, surface=surface, create=create)).auth_url


async def begin_connect(
    uid: str, signal: str, return_to: str | None = None, surface: str = "api", create: bool = False
) -> ConnectStart:
    """`create`: also ask for the permission to add things. Who gave it before is asked for it again, so that signing
    in again does not take it away."""
    ctx = get_ctx()
    connector = get_connector(signal)
    if create and not connector.info.creates:
        raise AppError(400, "unsupported", f"Nothing can be created in {connector.info.name}")
    if connector.info.creates and not create:
        create = bool((await ctx.store.get_connection(uid, signal) or {}).get("canCreate"))
    result = await connector.begin_connect(ctx, uid, return_to, create)
    if result.record is not None:
        await finish_connect(uid, signal, result.record, result.label, surface)
    elif result.start.kind == "oauth" and not await ctx.store.get_secret(uid, signal):
        # A form has nothing pending until it is submitted, and a signal that is signed in keeps working until the
        # new sign-in succeeds
        info = SIGNALS[signal]
        await ctx.store.put_connection(
            uid, signal,
            {"userId": uid, "signal": signal, "category": info.category, "mode": info.mode,
             "status": ConnectionStatus.PENDING.value, "lastError": None},
        )
    return result.start


async def _sign_in_failed(uid: str, signal: str, reason: str) -> None:
    """Show the reason, unless the signal is still signed in from before."""
    ctx = get_ctx()
    if not await ctx.store.get_secret(uid, signal):
        await ctx.store.put_connection(uid, signal, {"status": ConnectionStatus.DISCONNECTED.value, "lastError": reason})


async def complete_oauth(code: str, state: str) -> dict[str, Any]:
    ctx = get_ctx()
    st = await consume_state(ctx, state)
    signal = st["signal"]
    try:
        rec, label = await get_connector(signal).complete_oauth(ctx, st["uid"], code, st.get("verifier"))
    except Exception as e:
        reason = e.message if isinstance(e, AppError) else "Sign-in failed. Please try connecting again."
        await _sign_in_failed(st["uid"], signal, reason)
        raise
    await finish_connect(st["uid"], signal, rec, label, surface="oauth", create=bool(st.get("create")))
    return st


async def fail_oauth(state: str | None, error: str) -> dict[str, Any] | None:
    """Provider redirected back with ?error=... (user cancelled / denied consent)."""
    if not state:
        return None
    ctx = get_ctx()
    try:
        st = await consume_state(ctx, state)
    except AppError:
        return None
    await _sign_in_failed(st["uid"], st["signal"], f"Sign-in cancelled: {error}")
    return st


async def complete_form(uid: str, signal: str, payload: dict[str, Any], surface: str = "api") -> dict[str, Any]:
    ctx = get_ctx()
    rec, label = await get_connector(signal).complete_form(ctx, uid, payload)
    await finish_connect(uid, signal, rec, label, surface)
    return await get_status(uid, signal)


async def finish_connect(
    uid: str, signal: str, rec: SecretRecord, label: str | None, surface: str, create: bool = False
) -> None:
    """`create`: this sign-in asked for the permission to add things. Providers also give back permissions from an
    earlier sign-in, and those do not count: disconnecting ended them."""
    ctx = get_ctx()
    info = SIGNALS[signal]
    now = utcnow()
    before = await ctx.vault.load(uid, signal)
    if before and not rec.subscription:  # the connector ends the old subscription when it creates the new one
        rec.subscription = before.subscription
    await ctx.vault.save(rec)
    conn = Connection(
        user_id=uid, signal=signal, category=info.category, mode=info.mode,
        status=ConnectionStatus.CONNECTED, account_label=label, connected_at=now,
        next_poll_at=now if info.mode == Mode.POLL else None,
        can_create=create and get_connector(signal).can_create(rec),
    )
    doc = conn.to_doc()
    for keep in ("itemCount", "avgLatencyMs", "lastEventAt", "lastSyncAt"):  # keep history across reconnects
        doc.pop(keep, None)
    doc.update({"lastError": None, "notice": None, "disconnectedAt": None})
    await ctx.store.put_connection(uid, signal, doc)
    await audit(uid, "connect", signal, surface)
    # Initial cursor, subscriptions and a small backfill run asynchronously in the worker.
    await ctx.bus.publish({"type": "connected", "uid": uid, "signal": signal})


async def disconnect(uid: str, signal: str, purge: bool = False, surface: str = "api") -> dict[str, Any]:
    ctx = get_ctx()
    connector = get_connector(signal)
    doc = await ctx.store.get_connection(uid, signal)
    rec = await ctx.vault.load(uid, signal)
    if doc:
        try:
            await connector.disconnect(ctx, Connection.model_validate(doc), rec)  # unsubscribe / revoke (best effort)
        except Exception:
            log.exception("remote cleanup failed during disconnect")
    await ctx.vault.delete(uid, signal)
    for key, _ in await ctx.store.find_routes(uid, signal=signal):
        await ctx.store.delete_route(key)
    await ctx.store.put_connection(
        uid, signal,
        {"userId": uid, "signal": signal, "category": SIGNALS[signal].category,
         "status": ConnectionStatus.DISCONNECTED.value, "disconnectedAt": utcnow(), "accountLabel": None,
         "lastError": None, "notice": None, "nextPollAt": None, "subscriptionExpiresAt": None, "upcoming": None,
         "canCreate": False, "mode": SIGNALS[signal].mode},
    )
    deleted = 0
    if purge:
        deleted = await ctx.store.delete_items(uid, signal=signal)
        await ctx.store.put_connection(uid, signal, {"itemCount": 0, "avgLatencyMs": None, "lastEventAt": None})
    await audit(uid, "disconnect", signal, surface, purged=deleted)
    return {"signal": signal, "status": "disconnected", "deletedItems": deleted}


async def request_sync(uid: str, signal: str) -> None:
    ctx = get_ctx()
    doc = await ctx.store.get_connection(uid, signal)
    if not doc or doc.get("status") != ConnectionStatus.CONNECTED.value:
        raise AppError(409, "not_connected", f"{SIGNALS[signal].name} is not connected")
    if SIGNALS[signal].mode == Mode.DEVICE:
        raise AppError(400, "device_signal", "Device signals send data from the phone; nothing to sync")
    await ctx.bus.publish({"type": "poll", "uid": uid, "signal": signal})
