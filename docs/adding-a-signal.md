# Adding a signal

A signal is **one Python file**. The website, the phone app, the Teams tab, the Teams bot and the MCP server
read everything else from it: name, group, connect page, texts and status.

| Step | File |
|---|---|
| 1. Write the connector | `backend/app/connectors/<name>.py` (new) |
| 2. Add it to the list | one import and one line in [`registry.py`](../backend/app/connectors/registry.py) |
| 3. Add its logo | `mobile/assets/logos/<id>.png` (without one, the app shows the icon of its group) |
| 4. Only for its own sign-in | its two keys in [`config.py`](../backend/app/core/config.py) and [`.env.example`](../backend/.env.example) |
| 5. Refresh the app's copy of the list | `cd backend && uv run python -m app.core.services.catalog > ../mobile/src/lib/catalog.json` |
| 6. Test it | a test with recorded answers of the provider in `backend/tests/` |

Nothing else changes. `tests/test_new_signal.py` proves it: it adds a made-up signal in one file and takes
it through connect, capture, search and disconnect. `tests/test_generic.py` fails when shared code names a signal.

An app that is already installed shows the new signal too, because it asks the server for the list
(`GET /v1/catalog`). Only the logo needs a new version of the app.

## Choose the parts

| The provider... | Use |
|---|---|
| signs people in with OAuth | `OAuthConnector` and an `OAuthProvider` (or reuse `MICROSOFT` or `SLACK`) |
| is a Google product | `GoogleConnector`: only the permission it needs |
| sends notifications | `PushConnector`: `subscribe()`, `unsubscribe()` and a webhook. Without a working subscription it checks every minute by itself |
| is in Microsoft Graph and has a delta query | `GraphDeltaConnector`: only the addresses and `to_item()` |
| has a calendar | `CalendarConnector`: it also feeds "Next meetings" |
| needs an app password or another detail | `connect="form"` and `setup()` with the fields |
| is a device that can send a web request | `DeviceConnector` and `setup()` with the steps |
| has none of these | `Connector` with `mode=Mode.POLL`: only `sync()` |

## Example

```python
router = APIRouter()
FORGE = OAuthProvider(
    "forge", authorize_url="https://forge.example/authorize", token_url="https://forge.example/token",
    client_id_setting="forge_client_id", client_secret_setting="forge_client_secret",
)


@router.post("/webhooks/forge")
async def forge_changed(request: Request):
    """Check that it is really Forge, find the user, publish, answer. The reading happens in sync()."""
    body = await request.json()
    route = await get_ctx().store.get_route(f"forge:{body['hook']}")
    if route and same_secret(route["secret"], request.headers.get("x-forge-secret")):
        await get_ctx().bus.publish({"type": "webhook", "uid": route["uid"], "signal": route["signal"]})
    return Response(status_code=204)


class ForgeClient(ApiClient):
    name, base_url, provider = "Forge", "https://api.forge.example", FORGE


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
        found = await ForgeClient(ctx, rec).request("GET", "/comments", params={"since": rec.cursor["since"]})
        rec.cursor["since"] = to_iso(utcnow())
        return [
            self.item(rec.uid, kind=Kind.MESSAGE, external_id=c["id"], title=c["title"], body=c["text"],
                      actor=Actor(name=c["by"]), occurred_at=parse_iso(c["at"]))
            for c in found["comments"]
        ]
```

## Rules

1. **A notification is only a doorbell.** Check it, then let `sync()` read from the saved position (`rec.cursor`).
2. **`external_id` must stay the same** when the provider sends an item twice. The item id is made from it, so
   nothing is stored twice.
3. **Ask for read access only**, and never write a token to a log. A calendar that can also create events sets
   `creates="event"`, names the extra permission in `create_scope` and implements `create()`.
4. **The id never changes.** It is part of item ids and database paths.
5. **A new group** of signals is one entry in `CATEGORIES` in [`signals.py`](../backend/app/core/signals.py).
   The fifth group and later ones are grey in the chart until `series` in `mobile/src/theme.tsx` gets more colours.

## Put it online

`deploy.sh` and `push-secrets.sh` read the names of the settings from `.env.example`, so they need no change:

```bash
PROJECT_ID=my-project ./infra/push-secrets.sh && PROJECT_ID=my-project ./infra/deploy.sh
```

Register `https://<api>/oauth/callback/<provider>` as the redirect address in the provider's settings.
