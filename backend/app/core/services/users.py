"""User accounts: registration (100-user cap), profile bootstrap, account deletion."""

from __future__ import annotations

import asyncio
import logging

from app.core.auth import Principal
from app.core.context import get_ctx
from app.core.errors import AppError
from app.core.models import User
from app.core.util import sha1_hex, utcnow

log = logging.getLogger(__name__)


async def audit(uid: str, action: str, signal: str | None = None, surface: str = "api", **extra) -> None:
    await get_ctx().store.add_audit(
        {"uid": uid, "action": action, "signal": signal, "surface": surface, "at": utcnow(), **extra}
    )


async def register(email: str, password: str, display_name: str | None = None) -> User:
    ctx = get_ctx()
    email = email.strip().lower()
    if len(password) < 8:
        raise AppError(400, "weak_password", "Password must be at least 8 characters")
    if await ctx.store.find_user_by_email(email):
        raise AppError(409, "email_exists", "An account with this email already exists")
    if not await ctx.store.reserve_user_slot(ctx.settings.max_users):
        raise AppError(403, "user_cap", f"This MVP is limited to {ctx.settings.max_users} users")
    try:
        if ctx.settings.local_mode:
            uid = "u_" + sha1_hex(email)[:16]
        else:
            from firebase_admin import auth as fb_auth

            try:
                record = await asyncio.to_thread(
                    fb_auth.create_user, email=email, password=password, display_name=display_name or None
                )
            except fb_auth.EmailAlreadyExistsError as e:
                raise AppError(409, "email_exists", "An account with this email already exists") from e
            except ValueError as e:
                raise AppError(400, "invalid_input", str(e)) from e
            uid = record.uid
    except Exception:
        await ctx.store.release_user_slot()
        raise
    user = User(
        uid=uid, email=email, display_name=display_name, created_at=utcnow(),
        retention_days=ctx.settings.item_retention_days,
    )
    await ctx.store.put_user(uid, user.to_doc())
    await audit(uid, "register")
    return user


async def ensure_user(principal: Principal) -> dict:
    """Return the user doc, creating it on first sign-in (e.g. account created in Firebase console)."""
    ctx = get_ctx()
    doc = await ctx.store.get_user(principal.uid)
    if doc:
        return doc
    if principal.via not in ("firebase", "dev"):
        raise AppError(404, "no_user", "User profile not found")
    user = User(
        uid=principal.uid, email=principal.email or "", created_at=utcnow(),
        retention_days=ctx.settings.item_retention_days,
    )
    await ctx.store.put_user(principal.uid, user.to_doc())
    return user.to_doc()


async def find_by_email(email: str) -> dict | None:
    return await get_ctx().store.find_user_by_email(email.strip().lower())


async def delete_account(uid: str) -> None:
    from app.core.services.connections import disconnect
    from app.core.signals import SIGNALS

    ctx = get_ctx()
    for signal in SIGNALS:
        conn = await ctx.store.get_connection(uid, signal)
        if conn and conn.get("status") != "disconnected":
            try:
                await disconnect(uid, signal, purge=True)
            except Exception:
                log.exception("disconnect during account deletion failed", extra={"uid": uid, "signal": signal})
    for key, _ in await ctx.store.find_routes(uid):
        await ctx.store.delete_route(key)
    await ctx.store.delete_user(uid)
    await ctx.store.release_user_slot()
    await audit(uid, "delete_account")
    if not ctx.settings.local_mode:
        from firebase_admin import auth as fb_auth

        try:
            await asyncio.to_thread(fb_auth.delete_user, uid)
        except Exception:
            log.exception("firebase user deletion failed")
