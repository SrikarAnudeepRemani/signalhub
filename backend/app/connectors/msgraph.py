# In simple words: The Microsoft code that Teams, Outlook Mail and Outlook Calendar share: the sign-in, the
# subscription for changes, and the webhook that receives them. We accept only notifications that repeat our own
# secret.

"""Microsoft Graph: sign-in, change notifications and delta queries, shared by every Microsoft signal.

Outlook Mail and Outlook Calendar use push -> delta query. Teams uses push -> fetch that message.
"""

from __future__ import annotations

import logging
import secrets
from abc import abstractmethod
from datetime import timedelta
from typing import TYPE_CHECKING, Any

from fastapi import APIRouter, Request, Response
from fastapi.responses import PlainTextResponse

from app.connectors.base import PushConnector
from app.connectors.http import ApiClient
from app.connectors.oauth import OAuthConnector, OAuthProvider
from app.core.context import get_ctx
from app.core.errors import PermanentError
from app.core.models import CapturedItem
from app.core.util import parse_iso, same_secret, to_iso, utcnow
from app.core.vault import SecretRecord

if TYPE_CHECKING:
    from app.core.context import AppContext

log = logging.getLogger(__name__)
router = APIRouter()

MICROSOFT = OAuthProvider(
    "microsoft",
    authorize_url="https://login.microsoftonline.com/{settings.ms_oauth_tenant}/oauth2/v2.0/authorize",
    token_url="https://login.microsoftonline.com/{settings.ms_oauth_tenant}/oauth2/v2.0/token",
    client_id_setting="ms_client_id",
    client_secret_setting="ms_client_secret",
    extra={"prompt": "select_account", "response_mode": "query"},
)
BASE_SCOPES = ["openid", "profile", "email", "offline_access", "User.Read"]
SUBSCRIPTION_MINUTES = 4200  # just under 3 days, the longest Microsoft allows for chats


# ---- webhooks --------------------------------------------------------------------------------------
async def _verified(payload: dict):
    """Only notifications that repeat the secret we chose for that subscription."""
    ctx = get_ctx()
    for n in payload.get("value", []):
        route = await ctx.store.get_route(f"graph:{n.get('subscriptionId')}")
        if not route or not same_secret(route.get("clientState"), n.get("clientState")):
            log.warning("graph notification with unknown subscription / bad clientState ignored")
            continue
        yield n, route


@router.post("/webhooks/graph")
async def graph_notifications(request: Request, validationToken: str | None = None):  # noqa: N803
    if validationToken is not None:  # subscription validation handshake (must echo within 10 s)
        return PlainTextResponse(validationToken)
    changed: dict[tuple[str, str], list[str]] = {}
    async for n, route in _verified(await request.json()):
        changed.setdefault((route["uid"], route["signal"]), []).append(str(n.get("resource") or ""))
    for (uid, signal), resources in changed.items():  # one event per signal covers the whole batch
        await get_ctx().bus.publish({"type": "webhook", "uid": uid, "signal": signal, "payload": {"resources": resources}})
    return Response(status_code=202)


@router.post("/webhooks/graph/lifecycle")
async def graph_lifecycle(request: Request, validationToken: str | None = None):  # noqa: N803
    if validationToken is not None:
        return PlainTextResponse(validationToken)
    async for n, route in _verified(await request.json()):
        event = n.get("lifecycleEvent")
        base = {"uid": route["uid"], "signal": route["signal"]}
        if event in ("reauthorizationRequired", "subscriptionRemoved"):
            await get_ctx().bus.publish({**base, "type": "renew", "payload": {"force": event == "subscriptionRemoved"}})
        elif event == "missed":
            await get_ctx().bus.publish({**base, "type": "webhook"})
    return Response(status_code=202)


# ---- client and connectors -------------------------------------------------------------------------
class GraphClient(ApiClient):
    name = "Microsoft"
    base_url = "https://graph.microsoft.com/v1.0"
    provider = MICROSOFT

    async def collect(
        self, path: str, *, params: dict[str, str] | None = None, headers: dict[str, str] | None = None, max_pages: int = 20
    ) -> tuple[list[dict[str, Any]], str | None]:
        """Follow @odata.nextLink pages. Returns (rows, deltaLink or nextLink-to-resume)."""
        rows: list[dict[str, Any]] = []
        url: str | None = path
        first = True
        for _ in range(max_pages):
            data = await self.request("GET", url, params=params if first else None, headers=headers)
            first = False
            rows.extend(data.get("value", []))
            if data.get("@odata.deltaLink"):
                return rows, data["@odata.deltaLink"]
            url = data.get("@odata.nextLink")
            if not url:
                return rows, None
        return rows, url


class MicrosoftConnector(OAuthConnector, PushConnector):
    """Sign-in and change notifications. A signal adds its scopes, what to watch, and how to read its items."""

    webhooks = router
    provider = MICROSOFT
    change_type = "created"

    @abstractmethod
    def resource(self, rec: SecretRecord) -> str:
        """The Graph path to watch for changes."""

    def account_id(self, rec):
        return rec.credentials.get("ms_user_id")

    async def account(self, ctx, rec, tok):
        me = await GraphClient(ctx, rec).request("GET", "/me", params={"$select": "id,displayName,mail,userPrincipalName"})
        rec.credentials["ms_user_id"] = me.get("id")
        return me.get("mail") or me.get("userPrincipalName") or me.get("displayName") or "Microsoft account"

    async def subscribe(self, ctx, rec):
        api = ctx.settings.api_base_url.rstrip("/")
        client_state = secrets.token_urlsafe(24)
        sub = await GraphClient(ctx, rec).request("POST", "/subscriptions", json={
            "changeType": self.change_type,
            "notificationUrl": f"{api}/webhooks/graph",
            "lifecycleNotificationUrl": f"{api}/webhooks/graph/lifecycle",
            "resource": self.resource(rec),
            "expirationDateTime": to_iso(utcnow() + timedelta(minutes=SUBSCRIPTION_MINUTES)),
            "clientState": client_state,
        })
        expires = parse_iso(sub.get("expirationDateTime"))
        rec.subscription = {
            "id": sub["id"], "clientState": client_state, "resource": self.resource(rec), "changeType": self.change_type,
            "expiresAt": to_iso(expires) if expires else None,
        }
        await self.remember(ctx, rec, f"graph:{sub['id']}", expires, clientState=client_state)

    async def unsubscribe(self, ctx, rec):
        sub_id = rec.subscription.get("id")
        if sub_id:
            try:
                await GraphClient(ctx, rec).request("DELETE", f"/subscriptions/{sub_id}", ok_404=True)
            except Exception:
                log.warning("graph subscription delete failed (ignored)")
            await ctx.store.delete_route(f"graph:{sub_id}")
        rec.subscription = {}

    async def renew(self, ctx, conn, rec, force=False):
        sub_id = rec.subscription.get("id")
        if sub_id and not force:
            try:
                sub = await GraphClient(ctx, rec).request(
                    "PATCH", f"/subscriptions/{sub_id}",
                    json={"expirationDateTime": to_iso(utcnow() + timedelta(minutes=SUBSCRIPTION_MINUTES))},
                )
                expires = parse_iso(sub.get("expirationDateTime"))
                rec.subscription["expiresAt"] = to_iso(expires) if expires else None
                await ctx.store.put_connection(rec.uid, rec.signal, {"subscriptionExpiresAt": expires})
                return
            except PermanentError as e:
                if e.status != 404:
                    raise
        await super().renew(ctx, conn, rec, force)


class GraphDeltaConnector(MicrosoftConnector):
    """Change notification (doorbell) -> delta query (delivery)."""

    @abstractmethod
    async def initial_sync(self, ctx: AppContext, client: GraphClient, rec: SecretRecord, backfill: bool) -> list[CapturedItem]: ...

    @abstractmethod
    def to_item(self, uid: str, row: dict[str, Any], backfill: bool = False) -> CapturedItem | None: ...

    async def on_connected(self, ctx, conn, rec):
        items = await self.initial_sync(ctx, GraphClient(ctx, rec), rec, backfill=True)
        await self.start_push(ctx, rec)
        return items

    async def sync(self, ctx, conn, rec):
        client = GraphClient(ctx, rec)
        link = rec.cursor.get("deltaLink")
        if not link:
            return await self.initial_sync(ctx, client, rec, backfill=False)
        try:
            rows, nxt = await client.collect(link)
        except PermanentError as e:
            if e.status not in (400, 404, 410):  # 410 = delta token expired (syncStateNotFound)
                raise
            rec.cursor.pop("deltaLink", None)
            return await self.initial_sync(ctx, client, rec, backfill=False)
        if nxt:
            rec.cursor["deltaLink"] = nxt
        return [i for r in rows if (i := self.to_item(rec.uid, r)) is not None]
