# In simple words: Sends the Teams message that new items were captured. The worker calls it after saving. A
# user gets at most one message in 10 seconds, so it does not flood the chat.

"""The Teams bot's message "new item captured", sent by the worker after saving.

It uses two plain requests instead of the Teams SDK. Loading the SDK took 15 s in a fresh worker, and everything else
the worker had to do waited for it.
"""

from __future__ import annotations

import time

from app.connectors.registry import signal_name
from app.core.context import AppContext
from app.core.models import CapturedItem
from app.core.signals import CATEGORIES

_MIN_INTERVAL_SECONDS = 10
_last_sent: dict[str, float] = {}
_token: tuple[str, float] = ("", 0.0)  # the bot's own sign-in, and when it needs a new one


async def _bot_token(ctx: AppContext) -> str:
    global _token
    if time.monotonic() >= _token[1]:
        s = ctx.settings
        resp = await ctx.http.post(
            f"https://login.microsoftonline.com/{s.teams_bot_tenant_id or 'botframework.com'}/oauth2/v2.0/token",
            data={
                "grant_type": "client_credentials", "client_id": s.teams_bot_client_id,
                "client_secret": s.teams_bot_client_secret, "scope": "https://api.botframework.com/.default",
            },
        )
        resp.raise_for_status()
        answer = resp.json()
        _token = (answer["access_token"], time.monotonic() + answer["expires_in"] - 300)
    return _token[0]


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
    if now - _last_sent.get(uid, -_MIN_INTERVAL_SECONDS) < _MIN_INTERVAL_SECONDS:
        return
    _last_sent[uid] = now
    lines = []
    for i in live[:3]:
        snippet = i.body.replace("\n", " ")[:90]
        lines.append(f"- {CATEGORIES[i.category].emoji} **{i.title}** — {snippet} _({signal_name(i.signal)})_")
    more = f"\n\n…and {len(live) - 3} more" if len(live) > 3 else ""
    text = f"🔔 **{len(live)} new item{'s' if len(live) > 1 else ''} captured**\n\n" + "\n".join(lines) + more
    chat = ref["conversationId"]
    resp = await ctx.http.post(
        f"{ref['serviceUrl'].rstrip('/')}/v3/conversations/{chat}/activities",
        json={"type": "message", "text": text, "from": {"id": s.teams_bot_client_id}, "conversation": {"id": chat}},
        headers={"Authorization": f"Bearer {await _bot_token(ctx)}"},
    )
    resp.raise_for_status()
