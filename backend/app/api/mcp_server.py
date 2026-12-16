"""MCP server: SignalHub functionality for Glean (remote MCP server added as Actions), Claude,
Microsoft Copilot Studio, ChatGPT and any other MCP host. Same core services as the REST API.

Auth: personal API token (Settings -> AI & MCP access) sent as `Authorization: Bearer shp_pat_...`.
Production for Glean: "OAuth User" through the enterprise IdP (Entra ID) - see glean/README.md.
"""

# NOTE: no `from __future__ import annotations` here - the MCP SDK inspects real annotations
# to inject `Context` and to build tool input schemas.

from typing import Any

from fastapi import FastAPI
from fastapi.encoders import jsonable_encoder
from mcp.server.mcpserver import Context, MCPServer
from mcp.server.transport_security import TransportSecuritySettings

from app.core.auth import Principal, bearer_from_header, resolve_token
from app.core.services import connections, items
from app.core.services.overview import overview
from app.core.signals import SIGNALS

INSTRUCTIONS = (
    "SignalHub captures a user's information from 8 signals in near real time: Slack, Microsoft Teams, "
    "Outlook Mail, Apple Mail (iCloud), Apple Siri voice notes, Google Android calls/voice notes, Google Calendar "
    "and Outlook Calendar. Use get_overview for questions about today or the next meetings, list_signals to see what "
    "is connected, get_recent_items / search_items to answer "
    "questions about recent messages, emails, meetings, calls and voice notes, and connect_signal / "
    "disconnect_signal to manage connections. Always cite the signal and time of items you use."
)

mcp = MCPServer(name="SignalHub", instructions=INSTRUCTIONS, version="0.1.0")

_STATUS_KEYS = ("signal", "name", "category", "status", "mode", "accountLabel", "itemCount", "lastEventAt",
                "avgLatencyMs", "lastError", "notice")
_ITEM_KEYS = ("signal", "kind", "title", "body", "actor", "occurredAt", "sourceUrl", "latencyMs")


async def _principal(ctx: Context) -> Principal:
    headers = ctx.headers or {}
    token = bearer_from_header(headers.get("authorization") or headers.get("Authorization"))
    principal = await resolve_token(token) if token else None
    if principal is None or principal.via == "device":
        raise PermissionError(
            "Unauthorized. Create a personal API token in SignalHub (Settings -> AI & MCP access) and send it "
            "as 'Authorization: Bearer <token>'."
        )
    return principal


def _pick(row: dict[str, Any], keys: tuple[str, ...]) -> dict[str, Any]:
    return jsonable_encoder({k: row[k] for k in keys if row.get(k) not in (None, "", {}, [])})


@mcp.tool(description="List the 8 SignalHub signals with connection status, item counts and average capture latency.")
async def list_signals(ctx: Context) -> list[dict[str, Any]]:
    p = await _principal(ctx)
    return [_pick(r, _STATUS_KEYS) for r in await connections.list_status(p.uid)]


@mcp.tool(description="Get the status of one signal, e.g. 'slack', 'outlook_mail', 'google_calendar', 'siri'.")
async def get_signal_status(signal: str, ctx: Context) -> dict[str, Any]:
    p = await _principal(ctx)
    return _pick(await connections.get_status(p.uid, connections.parse_signal(signal)), _STATUS_KEYS)


@mcp.tool(
    description="Start connecting a signal. For Slack, Teams, Outlook and Google Calendar this returns a sign-in "
    "link the user must open. Apple Mail, Siri and Android must be set up in the SignalHub app."
)
async def connect_signal(signal: str, ctx: Context) -> dict[str, Any]:
    p = await _principal(ctx)
    sid = connections.parse_signal(signal)
    info = SIGNALS[sid]
    if info.connect_kind != "oauth":
        need = "an iCloud app-specific password" if info.connect_kind == "form" else "your phone"
        return {"signal": sid.value, "action": "open_app",
                "message": f"{info.name} needs {need}; connect it in the SignalHub app or Teams tab."}
    start = await connections.begin_connect(p.uid, sid, surface="mcp")
    return {"signal": sid.value, "action": "open_link", "url": start.auth_url,
            "message": f"Open this link to connect {info.name} (valid for 15 minutes)."}


@mcp.tool(description="Disconnect a signal: stops capture and revokes access. delete_data=true also deletes its items.")
async def disconnect_signal(signal: str, ctx: Context, delete_data: bool = False) -> dict[str, Any]:
    p = await _principal(ctx)
    return await connections.disconnect(p.uid, connections.parse_signal(signal), purge=delete_data, surface="mcp")


@mcp.tool(
    description="Today at a glance: a one-line summary, how many items arrived today per signal, the next meetings "
    "from both calendars, and signals that need attention. Pass the user's IANA time zone, e.g. 'America/Chicago'."
)
async def get_overview(ctx: Context, timezone: str | None = None) -> dict[str, Any]:
    p = await _principal(ctx)
    o = await overview(p.uid, timezone)
    return jsonable_encoder({k: o[k] for k in ("summary", "timezone", "connected", "total", "today", "upcoming", "attention")})


@mcp.tool(description="Most recent captured items (messages, emails, calendar events, calls, voice notes), newest first.")
async def get_recent_items(ctx: Context, signal: str | None = None, limit: int = 10) -> list[dict[str, Any]]:
    p = await _principal(ctx)
    sid = connections.parse_signal(signal).value if signal else None
    return [_pick(r, _ITEM_KEYS) for r in await items.recent(p.uid, sid, max(1, min(limit, 50)))]


@mcp.tool(description="Keyword search across captured items (titles, text, senders). Optionally filter by signal.")
async def search_items(query: str, ctx: Context, signal: str | None = None, limit: int = 10) -> list[dict[str, Any]]:
    p = await _principal(ctx)
    sid = connections.parse_signal(signal).value if signal else None
    return [_pick(r, _ITEM_KEYS) for r in await items.search(p.uid, query, sid, max(1, min(limit, 50)))]


def mount(app: FastAPI) -> None:
    """Expose the MCP Streamable HTTP endpoint at /mcp on the main FastAPI app."""
    sub = mcp.streamable_http_app(
        streamable_http_path="/mcp",
        json_response=True,
        stateless_http=True,
        # Bearer-token auth protects the endpoint; DNS-rebinding checks only matter for localhost servers.
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )
    app.router.routes.extend(sub.routes)
