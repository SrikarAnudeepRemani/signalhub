"""MCP endpoint (what Glean / Claude / Copilot call): JSON-RPC over Streamable HTTP with a PAT."""

import json

import httpx

from app.connectors.registry import SIGNALS
from app.core.context import get_ctx
from app.core.services.tokens import create_token

HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}


def rpc(method: str, params: dict | None = None, id_: int = 1) -> dict:
    return {"jsonrpc": "2.0", "id": id_, "method": method, "params": params or {}}


async def _call(client, token, method, params=None):
    headers = {**HEADERS, "Authorization": f"Bearer {token}", "MCP-Protocol-Version": "2025-06-18"}
    init = rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                              "clientInfo": {"name": "pytest", "version": "1"}}, 0)
    await client.post("/mcp", json=init, headers=headers)
    r = await client.post("/mcp", json=rpc(method, params), headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


async def test_mcp_lists_tools_and_returns_signals(ctx):
    from app.api.main import create_api_app

    app = create_api_app()
    async with app.router.lifespan_context(app):
        live_ctx = get_ctx()
        token, _ = await create_token("u9", "pat", "pytest")
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://api.test") as client:
            tools = await _call(client, token, "tools/list")
            names = {t["name"] for t in tools["result"]["tools"]}
            assert {"list_signals", "get_recent_items", "search_items", "connect_signal", "disconnect_signal"} <= names

            res = await _call(client, token, "tools/call", {"name": "list_signals", "arguments": {}})
            result = res["result"]
            assert not result.get("isError"), result
            payload = result.get("structuredContent") or json.loads(result["content"][0]["text"])
            rows = payload["result"] if isinstance(payload, dict) and "result" in payload else payload
            assert len(rows) == len(SIGNALS) and rows[0]["signal"] == "slack"

            bad = await _call(client, "shp_pat_wrong", "tools/call", {"name": "list_signals", "arguments": {}})
            assert bad["result"].get("isError") is True and "Create a new one" in bad["result"]["content"][0]["text"]
            fax = await _call(client, token, "tools/call", {"name": "get_signal_status", "arguments": {"signal": "fax"}})
            assert "Unknown signal 'fax'" in fax["result"]["content"][0]["text"]
        assert live_ctx is get_ctx()
