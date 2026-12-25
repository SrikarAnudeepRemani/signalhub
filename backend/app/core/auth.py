# In simple words: Checks who is calling. There are three kinds of keys: the Firebase login for the app,
# personal keys for AI assistants, and device keys that can only send data. We store only the hash of our own
# keys.

"""Authentication.

* Firebase ID tokens: mobile app + Teams tab (interactive sign-in)
* Personal API tokens (shp_pat_...): MCP clients (Glean, Claude, Copilot) and scripts
* Device tokens (shp_dev_...): Siri Shortcut / Android app, ingest only
Tokens are random 256-bit values; only their SHA-256 hash is stored (routes/tok:{hash}).
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

from fastapi import Header

from app.core.context import get_ctx
from app.core.errors import AppError
from app.core.util import sha256_hex

TOKEN_PREFIX = "shp_"


@dataclass
class Principal:
    uid: str
    email: str | None
    via: str  # firebase | pat | device | dev
    signal: str | None = None


def bearer_from_header(authorization: str | None) -> str | None:
    if not authorization:
        return None
    scheme, _, value = authorization.partition(" ")
    if scheme.lower() == "bearer" and value.strip():
        return value.strip()
    return None


async def resolve_token(token: str) -> Principal | None:
    ctx = get_ctx()
    if token.startswith(TOKEN_PREFIX):
        route = await ctx.store.get_route(f"tok:{sha256_hex(token)}")
        if not route:
            return None
        return Principal(uid=route["uid"], email=None, via=route["type"], signal=route.get("signal"))
    if ctx.settings.local_mode and token.startswith("dev:"):
        uid = token[4:]
        return Principal(uid=uid, email=f"{uid}@dev.local", via="dev")
    try:
        from firebase_admin import auth as fb_auth

        claims = await asyncio.to_thread(fb_auth.verify_id_token, token)
    except Exception:
        return None
    email = (claims.get("email") or "").lower() or None
    return Principal(uid=claims["uid"], email=email, via="firebase")


async def current_principal(authorization: str | None = Header(default=None)) -> Principal:
    token = bearer_from_header(authorization)
    if not token:
        raise AppError(401, "unauthorized", "Missing bearer token")
    principal = await resolve_token(token)
    if principal is None:
        raise AppError(401, "unauthorized", "Invalid or expired token")
    return principal


async def app_user(authorization: str | None = Header(default=None)) -> Principal:
    """Any token except device tokens (those may only ingest)."""
    principal = await current_principal(authorization)
    if principal.via == "device":
        raise AppError(403, "forbidden", "Device tokens can only send captured data")
    return principal
