"""Connect / disconnect orchestration, shared by every surface (REST, Teams bot, MCP)."""

from __future__ import annotations

import logging
from typing import Any

from app.connectors.oauth import consume_state
from app.connectors.registry import get_connector
from app.core.context import get_ctx
from app.core.errors import AppError
from app.core.models import Connection, ConnectionStatus, ConnectStart
from app.core.services.users import audit
from app.core.signals import SIGNALS, Mode, SignalId
from app.core.util import utcnow
from app.core.vault import SecretRecord

log = logging.getLogger(__name__)

_ALIASES = {
    "gcal": SignalId.GOOGLE_CALENDAR, "google": SignalId.GOOGLE_CALENDAR, "googlecalendar": SignalId.GOOGLE_CALENDAR,
    "outlook": SignalId.OUTLOOK_MAIL, "outlookmail": SignalId.OUTLOOK_MAIL, "outlookcalendar": SignalId.OUTLOOK_CALENDAR,
    "icloud": SignalId.APPLE_MAIL, "applemail": SignalId.APPLE_MAIL, "microsoftteams": SignalId.TEAMS,
    "apple_siri": SignalId.SIRI, "applesiri": SignalId.SIRI, "googleandroid": SignalId.ANDROID, "phone": SignalId.ANDROID,
}


def parse_signal(value: str) -> SignalId:
    key = value.strip().lower().replace("-", "_").replace(" ", "_")
    try:
        return SignalId(key)
    except ValueError:
        pass
    alias = _ALIASES.get(key.replace("_", ""))
    if alias:
        return alias
    names = ", ".join(s.value for s in SignalId)
    raise AppError(404, "unknown_signal", f"Unknown signal '{value}'. Use one of: {names}")


_STATUS_KEYS = (
    "mode", "status", "accountLabel", "connectedAt", "disconnectedAt", "lastEventAt", "lastSyncAt",
    "itemCount", "avgLatencyMs", "lastError", "notice",
)


async def list_status(uid: str) -> list[dict[str, Any]]:
    docs = {d.get("signal"): d for d in await get_ctx().store.list_connections(uid)}
    out = []
    for sid, info in SIGNALS.items():
        doc = docs.get(sid.value) or {}
        row: dict[str, Any] = {
            "signal": sid.value, "name": info.name, "category": info.category.value, "provider": info.provider,
            "connectKind": info.connect_kind, "description": info.description,
            "mode": info.default_mode.value, "status": ConnectionStatus.DISCONNECTED.value, "itemCount": 0,
        }
        row.update({k: doc[k] for k in _STATUS_KEYS if doc.get(k) is not None})
        out.append(row)
    return out


async def get_status(uid: str, signal: SignalId) -> dict[str, Any]:
    return next(r for r in await list_status(uid) if r["signal"] == signal.value)


async def begin_connect(uid: str, signal: SignalId, return_to: str | None = None, surface: str = "api") -> ConnectStart:
    ctx = get_ctx()
    connector = get_connector(signal)
    result = await connector.begin_connect(ctx, uid, return_to)
    if result.record is not None:
        await finish_connect(uid, signal, result.record, result.label, surface)
    elif result.start.kind == "oauth":  # a form has nothing pending until it is submitted
        info = SIGNALS[signal]
        await ctx.store.put_connection(
            uid, signal.value,
            {"userId": uid, "signal": signal.value, "category": info.category.value, "mode": info.default_mode.value,
             "status": ConnectionStatus.PENDING.value, "lastError": None},
        )
    return result.start


async def complete_oauth(code: str, state: str) -> dict[str, Any]:
    ctx = get_ctx()
    st = await consume_state(ctx, state)
    signal = SignalId(st["signal"])
    try:
        rec, label = await get_connector(signal).complete_oauth(ctx, st["uid"], code, st.get("verifier"))
    except Exception as e:
        reason = e.message if isinstance(e, AppError) else "Sign-in failed. Please try connecting again."
        await ctx.store.put_connection(
            st["uid"], signal.value, {"status": ConnectionStatus.DISCONNECTED.value, "lastError": reason}
        )
        raise
    await finish_connect(st["uid"], signal, rec, label, surface="oauth")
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
    await ctx.store.put_connection(
        st["uid"], st["signal"], {"status": ConnectionStatus.DISCONNECTED.value, "lastError": f"Sign-in cancelled: {error}"}
    )
    return st


async def complete_form(uid: str, signal: SignalId, payload: dict[str, Any], surface: str = "api") -> dict[str, Any]:
    ctx = get_ctx()
    rec, label = await get_connector(signal).complete_form(ctx, uid, payload)
    await finish_connect(uid, signal, rec, label, surface)
    return await get_status(uid, signal)


async def finish_connect(uid: str, signal: SignalId, rec: SecretRecord, label: str | None, surface: str) -> None:
    ctx = get_ctx()
    info = SIGNALS[signal]
    now = utcnow()
    await ctx.vault.save(rec)
    conn = Connection(
        user_id=uid, signal=signal, category=info.category, mode=info.default_mode,
        status=ConnectionStatus.CONNECTED, account_label=label, connected_at=now,
        next_poll_at=now if info.default_mode == Mode.POLL else None,
    )
    doc = conn.to_doc()
    for keep in ("itemCount", "avgLatencyMs", "lastEventAt", "lastSyncAt"):  # keep history across reconnects
        doc.pop(keep, None)
    doc.update({"lastError": None, "notice": None, "disconnectedAt": None})
    await ctx.store.put_connection(uid, signal.value, doc)
    await audit(uid, "connect", signal.value, surface)
    # Initial cursor, subscriptions and a small backfill run asynchronously in the worker.
    await ctx.bus.publish({"type": "connected", "uid": uid, "signal": signal.value})


async def disconnect(uid: str, signal: SignalId | str, purge: bool = False, surface: str = "api") -> dict[str, Any]:
    ctx = get_ctx()
    signal = SignalId(signal)
    connector = get_connector(signal)
    doc = await ctx.store.get_connection(uid, signal.value)
    rec = await ctx.vault.load(uid, signal.value)
    if doc:
        try:
            await connector.disconnect(ctx, Connection.model_validate(doc), rec)  # unsubscribe / revoke (best effort)
        except Exception:
            log.exception("remote cleanup failed during disconnect")
    await ctx.vault.delete(uid, signal.value)
    for key, _ in await ctx.store.find_routes(uid, signal=signal.value):
        await ctx.store.delete_route(key)
    await ctx.store.put_connection(
        uid, signal.value,
        {"userId": uid, "signal": signal.value, "category": SIGNALS[signal].category.value,
         "status": ConnectionStatus.DISCONNECTED.value, "disconnectedAt": utcnow(), "accountLabel": None,
         "lastError": None, "notice": None, "nextPollAt": None, "subscriptionExpiresAt": None, "upcoming": None,
         "mode": SIGNALS[signal].default_mode.value},
    )
    deleted = 0
    if purge:
        deleted = await ctx.store.delete_items(uid, signal=signal.value)
        await ctx.store.put_connection(uid, signal.value, {"itemCount": 0, "avgLatencyMs": None, "lastEventAt": None})
    await audit(uid, "disconnect", signal.value, surface, purged=deleted)
    return {"signal": signal.value, "status": "disconnected", "deletedItems": deleted}


async def request_sync(uid: str, signal: SignalId) -> None:
    ctx = get_ctx()
    doc = await ctx.store.get_connection(uid, signal.value)
    if not doc or doc.get("status") != ConnectionStatus.CONNECTED.value:
        raise AppError(409, "not_connected", f"{SIGNALS[signal].name} is not connected")
    if SIGNALS[signal].default_mode == Mode.DEVICE:
        raise AppError(400, "device_signal", "Device signals send data from the phone; nothing to sync")
    await ctx.bus.publish({"type": "poll", "uid": uid, "signal": signal.value})
