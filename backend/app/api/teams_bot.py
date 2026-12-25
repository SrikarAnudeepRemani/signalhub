# In simple words: Answers people who write to our bot in Teams, with commands such as today, status, recent and
# search. It finds the user by work email and checks that they signed in to that same Microsoft account.

"""Microsoft Teams bot (Teams SDK for Python) mounted on the same FastAPI app at /api/messages.

Commands: help · today · status · recent [signal] · search <text> · connect <signal> · disconnect <signal> ·
notify on|off
The bot finds the SignalHub account by the work email, and answers only when that account is signed in to the same
Microsoft account. Otherwise anyone could register with a colleague's address and receive what the colleague connects.
"""

from __future__ import annotations

import logging
import re
import time
from datetime import UTC, date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import FastAPI

from app.connectors.registry import SIGNALS, names, signal_name
from app.core.config import get_settings
from app.core.context import get_ctx
from app.core.errors import AppError
from app.core.services import connections, items, users
from app.core.services.overview import overview
from app.core.signals import CATEGORIES
from app.core.util import parse_iso, utcnow

log = logging.getLogger(__name__)

STATUS_ICONS = {"connected": "✅", "pending": "⏳", "error": "⚠️", "disconnected": "⚪"}
HELP = (
    "**SignalHub commands**\n\n"
    "- `today` — summary of the day and your next meetings\n"
    "- `status` — connection status of your signals\n"
    "- `recent [signal]` — latest captured items (e.g. `recent slack`)\n"
    "- `search <words>` — search everything captured\n"
    f"- `connect <signal>` — get a sign-in link ({', '.join(i for i, s in SIGNALS.items() if s.connect == 'oauth')})\n"
    "- `disconnect <signal>` — stop capture and revoke access\n"
    "- `notify on` / `notify off` — tell me here when something is captured\n\n"
    "Open the **SignalHub** tab for the full dashboard."
)
_AT = re.compile(r"<at>.*?</at>", re.I)
_GREET_AGAIN_SECONDS = 600
_greeted: dict[str, float] = {}  # conversation -> when


def ago(value) -> str:
    if not isinstance(value, datetime):
        return "never"
    secs = int((utcnow() - value).total_seconds())
    if secs < 60:
        return f"{max(secs, 0)}s ago"
    if secs < 3600:
        return f"{secs // 60}m ago"
    if secs < 86400:
        return f"{secs // 3600}h ago"
    return f"{secs // 86400}d ago"


def render_status(rows: list[dict]) -> str:
    lines = ["**Your SignalHub signals**", ""]
    for r in rows:
        icon = STATUS_ICONS.get(r["status"], "⚪")
        if r["status"] == "connected":
            count = r.get("itemCount") or 0
            facts = [r.get("accountLabel"), f"{count} item{'' if count == 1 else 's'}" if count else "nothing captured yet"]
            if count and r.get("lastEventAt"):
                facts.append(f"last {ago(r['lastEventAt'])}")
            if r.get("avgLatencyMs") is not None:
                facts.append(f"captured in {r['avgLatencyMs'] / 1000:.1f} s")
            extra = " · ".join(f for f in facts if f)
        elif r["status"] == "error":
            extra = r.get("lastError") or "needs attention"
        else:
            extra = r["status"].replace("disconnected", "not connected")
        lines.append(f"- {icon} **{r['name']}** — {extra}")
    return "\n".join(lines)


def render_items(rows: list[dict], title: str) -> str:
    if not rows:
        return f"**{title}**\n\nNothing captured yet."
    lines = [f"**{title}**", ""]
    for r in rows:
        icon = CATEGORIES[r["category"]].emoji if r.get("category") in CATEGORIES else "•"
        actor = (r.get("actor") or {}).get("name")
        body = (r.get("body") or "").replace("\n", " ")
        snippet = (body[:110] + "…") if len(body) > 110 else body
        when = r.get("occurredAt", "")[:16].replace("T", " ")
        lines.append(f"- {icon} **{r.get('title')}**" + (f" — {actor}" if actor else "") + f"\n  {snippet} _({signal_name(r.get('signal', ''))} · {when} UTC)_")
    return "\n".join(lines)


def render_today(o: dict[str, Any]) -> str:
    zone = UTC if o["timezone"] == "UTC" else ZoneInfo(o["timezone"])
    lines = [f"**Today** — {o['summary']}"]
    if o["upcoming"]:
        lines += ["", "**Next meetings**", ""]
    for m in o["upcoming"][:5]:
        if m["allDay"]:
            when = f"{date.fromisoformat(m['start']):%a %d %b}, all day"
        else:
            when = parse_iso(m["start"]).astimezone(zone).strftime("%a %d %b, %I:%M %p")
        join = f" — [Join]({m['joinUrl']})" if m.get("joinUrl") else ""
        lines.append(f"- **{m['title']}** · {when}{' UTC' if zone is UTC and not m['allDay'] else ''}{join}")
    for a in o["attention"]:
        lines += ["", f"⚠️ **{a['name']}**: {a['reason']}"]
    return "\n".join(lines)


def _time_zone(activity) -> str | None:
    """Teams sends the user's time zone in a clientInfo entity."""
    for e in getattr(activity, "entities", None) or []:
        if getattr(e, "timezone", None):
            return e.timezone
    return None


async def _resolve_user(ctx) -> str:
    """The SignalHub account of the person who writes. Without one, the error says what to do."""
    frm = ctx.activity.from_
    email, account_id = getattr(frm, "email", None), getattr(frm, "aad_object_id", None)
    if not (email and account_id):
        try:
            member = await ctx.api.conversations.members(ctx.activity.conversation.id).get(frm.id)
            email = email or member.email or member.user_principal_name
            account_id = account_id or member.aad_object_id
        except Exception:
            log.warning("teams member lookup failed")
    user = await users.find_by_email(email) if email else None
    if not user:
        raise AppError(
            404, "no_account",
            f"I couldn't find a SignalHub account for **{email or 'your Teams user'}**. "
            "Open the **SignalHub** tab and register with this work email, then say `status`.",
        )
    if not await connections.owns_account(user["uid"], "Microsoft", account_id):
        raise AppError(
            403, "not_proven",
            f"First I need to know that **{email}** is you. Open the **SignalHub** tab, log in, and connect one of your "
            "Microsoft signals with this account. Then say `status`.",
        )
    return user["uid"]


async def handle_message(ctx) -> None:
    text = _AT.sub("", ctx.activity.text or "").strip()
    try:
        uid = await _resolve_user(ctx)
    except AppError as e:
        await ctx.send(e.message)
        return
    cmd, _, arg = text.partition(" ")
    cmd, arg = cmd.lower(), arg.strip()
    store = get_ctx().store
    notify = (await store.get_teams_ref(uid) or {}).get("notify", True)
    if cmd == "notify" and arg.lower() in ("on", "off"):
        notify = arg.lower() == "on"
    await store.put_teams_ref(
        uid, {"conversationId": ctx.activity.conversation.id, "serviceUrl": ctx.activity.service_url,
              "notify": notify, "updatedAt": utcnow()},
    )
    try:
        if cmd in ("", "help", "hi", "hello"):
            await ctx.send(HELP)
        elif cmd == "today":
            await ctx.send(render_today(await overview(uid, _time_zone(ctx.activity))))
        elif cmd == "notify":
            await ctx.send(f"Notifications are **{'on' if notify else 'off'}**. Change it with `notify on` or `notify off`.")
        elif cmd == "status":
            await ctx.send(render_status(await connections.list_status(uid)))
        elif cmd == "recent":
            sid = connections.parse_signal(arg) if arg else None
            title = f"Latest from {signal_name(sid)}" if sid else "Latest captured items"
            await ctx.send(render_items(await items.recent(uid, sid, 5), title))
        elif cmd == "search":
            if not arg:
                await ctx.send("Usage: `search <words>`")
                return
            await ctx.send(render_items(await items.search(uid, arg, None, 5), f"Results for “{arg}”"))
        elif cmd == "connect":
            sid = connections.parse_signal(arg or "?")
            url = await connections.sign_in_link(uid, sid, surface="bot")
            if url:
                await ctx.send(f"[**Connect {signal_name(sid)}**]({url}) — the link is valid for 15 minutes.")
            else:
                await ctx.send(f"{signal_name(sid)} needs a few steps. Connect it from the **SignalHub** tab.")
        elif cmd == "disconnect":
            sid = connections.parse_signal(arg or "?")
            await connections.disconnect(uid, sid, surface="bot")
            await ctx.send(f"⚪ {signal_name(sid)} disconnected. Capture stopped and access revoked.")
        else:
            await ctx.send(f"I didn't get “{text}”.\n\n{HELP}")
    except AppError as e:
        await ctx.send(f"⚠️ {e.message}")


async def welcome(ctx) -> None:
    """Teams can report one installation twice, a few seconds apart."""
    chat, now = ctx.activity.conversation.id, time.monotonic()
    if now - _greeted.get(chat, -_GREET_AGAIN_SECONDS) < _GREET_AGAIN_SECONDS:
        return
    _greeted[chat] = now
    await ctx.send(f"👋 Hi! I'm **SignalHub**. I bring {names()} into one place.\n\n{HELP}")


def attach_teams_bot(app: FastAPI):
    """Create the Teams App bound to our FastAPI app (route registered on initialize())."""
    s = get_settings()
    if not (s.teams_bot_client_id and s.teams_bot_client_secret):
        log.info("Teams bot disabled (TEAMS_BOT_CLIENT_ID/SECRET not set)")
        return None
    from microsoft_teams.apps import App, FastAPIAdapter

    teams = App(
        client_id=s.teams_bot_client_id,
        client_secret=s.teams_bot_client_secret,
        tenant_id=s.teams_bot_tenant_id or None,
        http_server_adapter=FastAPIAdapter(app=app),
    )

    @teams.on_message
    async def _on_message(ctx) -> None:
        await handle_message(ctx)

    @teams.on_install_add
    async def _on_install(ctx) -> None:
        await welcome(ctx)

    return teams
