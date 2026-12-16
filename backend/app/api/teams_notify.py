"""Proactive Teams notifications ("new item captured") sent from the worker after ingestion."""

from __future__ import annotations

import logging
import time

from app.core.context import AppContext
from app.core.models import CapturedItem
from app.core.signals import SIGNALS

log = logging.getLogger(__name__)
_ICONS = {"messaging": "💬", "email": "✉️", "voice": "🎙️", "calendar": "📅"}
_MIN_INTERVAL_SECONDS = 10
_last_sent: dict[str, float] = {}
_bot = None


async def _get_bot(ctx: AppContext):
    global _bot
    if _bot is None:
        from microsoft_teams.apps import App

        s = ctx.settings
        _bot = App(client_id=s.teams_bot_client_id, client_secret=s.teams_bot_client_secret,
                   tenant_id=s.teams_bot_tenant_id or None)
        await _bot.initialize()
    return _bot


async def notify_new_items(ctx: AppContext, uid: str, new_items: list[CapturedItem]) -> None:
    s = ctx.settings
    if not (s.teams_bot_client_id and s.teams_bot_client_secret):
        return
    live = [i for i in new_items if not i.backfill]
    if not live:
        return
    ref = await ctx.store.get_teams_ref(uid)
    if not ref or not ref.get("notify", True):
        return
    now = time.monotonic()
    if now - _last_sent.get(uid, 0.0) < _MIN_INTERVAL_SECONDS:
        return
    _last_sent[uid] = now
    lines = []
    for i in live[:3]:
        name = SIGNALS[i.signal].name
        snippet = i.body.replace("\n", " ")[:90]
        lines.append(f"- {_ICONS.get(i.category, '•')} **{i.title}** — {snippet} _({name})_")
    more = f"\n\n…and {len(live) - 3} more" if len(live) > 3 else ""
    text = f"🔔 **{len(live)} new item{'s' if len(live) > 1 else ''} captured**\n\n" + "\n".join(lines) + more
    bot = await _get_bot(ctx)
    await bot.send(ref["conversationId"], text, service_url=ref.get("serviceUrl"))
