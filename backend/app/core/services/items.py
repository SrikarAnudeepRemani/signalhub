# In simple words: Gives the recent items and does the search. The search looks for the words in the latest 400
# items.

"""Read side of captured items: recent feed + simple keyword search (shared by REST, Teams bot, MCP)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from app.core.context import get_ctx


def public_item(doc: dict[str, Any]) -> dict[str, Any]:
    out = {k: v for k, v in doc.items() if k not in ("userId", "expireAt")}
    for key in ("occurredAt", "capturedAt"):
        value = out.get(key)
        if isinstance(value, datetime):
            out[key] = value.isoformat()
    return out


async def recent(uid: str, signal: str | None = None, limit: int = 20, before: datetime | None = None) -> list[dict]:
    limit = max(1, min(limit, 200))
    rows = await get_ctx().store.list_items(uid, signal=signal, limit=limit, before=before)
    return [public_item(r) for r in rows]


def _haystack(row: dict[str, Any]) -> str:
    actor = row.get("actor") or {}
    parts = [row.get("title"), row.get("body"), actor.get("name"), actor.get("address"), row.get("signal")]
    return " ".join(p for p in parts if p).lower()


async def search(uid: str, query: str, signal: str | None = None, limit: int = 20) -> list[dict]:
    """MVP keyword search over the latest 400 items (per-user data is small).
    Upgrade path: Firestore vector search with embeddings, or Glean (indexed datasource)."""
    terms = [t for t in query.lower().split() if t]
    rows = await get_ctx().store.list_items(uid, signal=signal, limit=400)
    hits = [r for r in rows if all(t in _haystack(r) for t in terms)] if terms else rows
    return [public_item(r) for r in hits[: max(1, min(limit, 100))]]
