from datetime import timedelta

from app.core.context import get_ctx
from app.core.signals import SIGNALS, SignalId
from app.core.util import utcnow
from app.core.vault import SecretRecord


async def seed_connection(uid: str, signal: SignalId, *, credentials=None, cursor=None, subscription=None, mode=None):
    """Create a connected signal without going through OAuth (tests only)."""
    ctx = get_ctx()
    info = SIGNALS[signal]
    rec = SecretRecord(
        uid=uid, signal=signal.value,
        credentials=credentials or {"access_token": "at", "expires_at": (utcnow() + timedelta(hours=1)).timestamp()},
        cursor=cursor or {}, subscription=subscription or {},
    )
    await ctx.vault.save(rec)
    await ctx.store.put_connection(
        uid, signal.value,
        {"userId": uid, "signal": signal.value, "category": info.category.value,
         "mode": (mode or info.default_mode).value if hasattr(mode or info.default_mode, "value") else mode,
         "status": "connected", "connectedAt": utcnow(), "itemCount": 0},
    )
    return rec


async def items_for(uid: str, signal: str | None = None):
    return await get_ctx().store.list_items(uid, signal=signal, limit=200)
