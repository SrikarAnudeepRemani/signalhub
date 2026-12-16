"""Adding a signal touches no shared code: everything below is what docs/adding-a-signal.md asks for, in one file.

The made-up signal uses all the parts a real one can have: its own sign-in provider, a webhook with a check,
its own way to read items, and a connect page.
"""

import httpx
import pytest
from fastapi import APIRouter, Request, Response

from app.api import mcp_server, teams_bot
from app.connectors import registry
from app.connectors.base import PushConnector
from app.connectors.http import ApiClient
from app.connectors.oauth import OAuthConnector, OAuthProvider
from app.core.config import Settings
from app.core.context import get_ctx
from app.core.models import Actor, Kind, Mode
from app.core.services import connections
from app.core.signals import SignalInfo
from app.core.util import parse_iso, same_secret, to_iso, utcnow
from tests.conftest import auth

API = "https://api.forge.test"


# ---- the new file: app/connectors/forge.py ----------------------------------------------------------
router = APIRouter()
FORGE = OAuthProvider(
    "forge", authorize_url="https://forge.test/authorize", token_url="https://forge.test/token",
    client_id_setting="forge_client_id", client_secret_setting="forge_client_secret",
)


@router.post("/webhooks/forge")
async def forge_changed(request: Request):
    body = await request.json()
    route = await get_ctx().store.get_route(f"forge:{body['hook']}")
    if route and same_secret(route["secret"], request.headers.get("x-forge-secret")):
        await get_ctx().bus.publish({"type": "webhook", "uid": route["uid"], "signal": route["signal"]})
    return Response(status_code=204)


class ForgeClient(ApiClient):
    name, base_url, provider = "Forge", API, FORGE


class ForgeConnector(OAuthConnector, PushConnector):
    info = SignalInfo(
        id="forge", name="Forge Reviews", category="messaging", provider="Forge", mode=Mode.PUSH, connect="oauth",
        description="Review requests and comments", aliases=("reviews",),
    )
    webhooks, provider, scopes = router, FORGE, ["comments:read"]

    async def account(self, ctx, rec, tok):
        return (await ForgeClient(ctx, rec).request("GET", "/me"))["login"]

    async def subscribe(self, ctx, rec):
        hook = await ForgeClient(ctx, rec).request("POST", "/hooks", json={"url": f"{ctx.settings.api_base_url}/webhooks/forge"})
        rec.subscription = {"id": hook["id"]}
        await self.remember(ctx, rec, f"forge:{hook['id']}", None, secret=hook["secret"])

    async def unsubscribe(self, ctx, rec):
        await ForgeClient(ctx, rec).request("DELETE", f"/hooks/{rec.subscription['id']}", ok_404=True)

    async def on_connected(self, ctx, conn, rec):
        rec.cursor["since"] = to_iso(utcnow())
        await self.start_push(ctx, rec)
        return []

    async def sync(self, ctx, conn, rec):
        rows = (await ForgeClient(ctx, rec).request("GET", "/comments", params={"since": rec.cursor["since"]}))["comments"]
        rec.cursor["since"] = to_iso(utcnow())
        return [
            self.item(rec.uid, kind=Kind.MESSAGE, external_id=c["id"], title=c["title"], body=c["text"],
                      actor=Actor(name=c["by"]), occurred_at=parse_iso(c["at"]),
                      metadata={"conversation": {"type": "channel", "name": c["title"]}})
            for c in rows
        ]


# ---- its two keys in app/core/config.py ---------------------------------------------------------------
class WithForgeKeys(Settings):
    forge_client_id: str = "forge-client"
    forge_client_secret: str = "forge-secret"


@pytest.fixture
def forge(ctx, monkeypatch):
    monkeypatch.setattr(ctx, "settings", WithForgeKeys())
    monkeypatch.setitem(registry.CONNECTORS, "forge", ForgeConnector())  # the added line in registry.py
    monkeypatch.setitem(registry.SIGNALS, "forge", ForgeConnector.info)


async def test_a_ninth_signal_needs_no_change_to_shared_code(forge, client, ctx, mock_http):
    mock_http.post("https://forge.test/token").mock(return_value=httpx.Response(200, json={"access_token": "t", "expires_in": 3600}))
    mock_http.get(f"{API}/me").mock(return_value=httpx.Response(200, json={"login": "ana"}))
    mock_http.post(f"{API}/hooks").mock(return_value=httpx.Response(201, json={"id": "h1", "secret": "s3cret"}))
    removed = mock_http.delete(f"{API}/hooks/h1").mock(return_value=httpx.Response(204))
    mock_http.get(f"{API}/comments").mock(return_value=httpx.Response(200, json={"comments": [
        {"id": "c1", "title": "Payment page", "text": "Please check the totals", "by": "Ben", "at": to_iso(utcnow())}]}))

    # The app draws it from the catalog, and the status board lists it
    catalog = (await client.get("/v1/catalog")).json()
    assert [s["id"] for s in catalog["signals"]][-1] == "forge" and len(catalog["signals"]) == 9
    assert "https://forge.test/" in catalog["signInPages"]
    board = (await client.get("/v1/signals", headers=auth())).json()["signals"]
    assert board[-1] | {"signal": "forge", "name": "Forge Reviews", "status": "disconnected"} == board[-1]

    # Connect, in the same sign-in flow as every other provider
    start = (await client.post("/v1/connections/reviews/connect", headers=auth(), json={})).json()
    url = httpx.URL(start["authUrl"])
    assert url.host == "forge.test" and url.params["client_id"] == "forge-client"
    assert (await client.get("/oauth/callback/forge", params={"code": "c", "state": url.params["state"]})).status_code == 200
    status = await connections.get_status("u1", "forge")
    assert (status["status"], status["mode"], status["accountLabel"]) == ("connected", "push", "ana")

    # Capture through its own webhook: a wrong secret is ignored, and a repeated event is stored once
    for secret in ("wrong", "s3cret", "s3cret"):
        assert (await client.post("/webhooks/forge", json={"hook": "h1"}, headers={"x-forge-secret": secret})).status_code == 204
    feed = (await client.get("/v1/items", params={"signal": "forge"}, headers=auth())).json()["items"]
    assert [(i["title"], i["category"], i["actor"]["name"]) for i in feed] == [("Payment page", "messaging", "Ben")]
    assert len((await client.get("/v1/items/search", params={"q": "totals"}, headers=auth())).json()["items"]) == 1
    overview = (await client.get("/v1/overview", headers=auth())).json()
    assert (overview["connected"], overview["total"], overview["today"]["signals"]) == (1, 9, {"forge": 1})

    # The Teams bot and the assistants know it too
    assert "Forge Reviews" in teams_bot.render_status(await connections.list_status("u1"))
    assert "Forge Reviews" in teams_bot.render_items(feed, "Latest") and mcp_server.signal_name("forge") == "Forge Reviews"

    # Disconnect removes the subscription, the stored keys and the route
    assert (await client.delete("/v1/connections/forge", headers=auth())).json()["status"] == "disconnected"
    assert removed.called and await ctx.store.get_secret("u1", "forge") is None and await ctx.store.get_route("forge:h1") is None
