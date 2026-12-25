# In simple words: Creates, lists and removes our own keys, for AI assistants and for phones. A key is shown
# only once, and we store only its hash.

"""Personal API tokens (MCP / scripts) and device tokens (Siri Shortcut, Android app)."""

from __future__ import annotations

import secrets

from app.core.auth import TOKEN_PREFIX
from app.core.context import get_ctx
from app.core.util import sha256_hex, utcnow


def new_token(kind: str) -> str:
    return f"{TOKEN_PREFIX}{kind}_{secrets.token_urlsafe(32)}"


async def create_token(uid: str, type_: str, label: str, signal: str | None = None) -> tuple[str, dict]:
    """type_: 'pat' (personal API token) or 'device'. Returns (token shown once, metadata)."""
    token = new_token("pat" if type_ == "pat" else "dev")
    digest = sha256_hex(token)
    meta = {
        "uid": uid,
        "type": type_,
        "signal": signal,
        "label": label,
        "tokenId": digest[:12],
        "createdAt": utcnow(),
    }
    await get_ctx().store.put_route(f"tok:{digest}", meta)
    return token, meta


async def list_tokens(uid: str, type_: str = "pat") -> list[dict]:
    rows = await get_ctx().store.find_routes(uid, type_=type_)
    return [
        {"id": m["tokenId"], "label": m.get("label"), "signal": m.get("signal"), "createdAt": m.get("createdAt")}
        for _, m in rows
    ]


async def revoke_token(uid: str, token_id: str) -> bool:
    store = get_ctx().store
    for key, meta in await store.find_routes(uid):
        if meta.get("tokenId") == token_id and meta.get("type") in ("pat", "device"):
            await store.delete_route(key)
            return True
    return False
