"""Microsoft Graph: shared client, OAuth, subscription manager and the push+delta base connector.

Reused by three signals: Outlook Mail and Outlook Calendar (push -> delta sync) and Teams (push -> fetch message).
"""

from __future__ import annotations

import logging
import secrets
from abc import abstractmethod
from datetime import timedelta
from typing import TYPE_CHECKING, Any

from app.connectors.base import Connector, ConnectResult, switch_to_poll
from app.connectors.oauth import MICROSOFT, access_token, exchange_code, start_oauth, token_credentials
from app.core.errors import PermanentError, ReauthRequired, TransientError
from app.core.models import CapturedItem, Connection, ConnectStart
from app.core.util import parse_iso, provider_error, to_iso, utcnow
from app.core.vault import SecretRecord

if TYPE_CHECKING:
    from app.core.context import AppContext

log = logging.getLogger(__name__)

GRAPH = "https://graph.microsoft.com/v1.0"
BASE_SCOPES = ["openid", "profile", "email", "offline_access", "User.Read"]
SUBSCRIPTION_MINUTES = 4200  # just under 3 days: valid for Outlook messages/events


class GraphClient:
    def __init__(self, ctx: AppContext, rec: SecretRecord) -> None:
        self.ctx = ctx
        self.rec = rec

    async def request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, str] | None = None,
        json: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        ok_404: bool = False,
    ) -> dict[str, Any]:
        url = path if path.startswith("https://") else f"{GRAPH}{path}"
        token = await access_token(self.ctx, MICROSOFT, self.rec)
        hdrs = {"Authorization": f"Bearer {token}", "Accept": "application/json", **(headers or {})}
        resp = await self.ctx.http.request(method, url, params=params, json=json, headers=hdrs)
        if resp.status_code == 401:
            raise ReauthRequired("Microsoft rejected the access token")
        if resp.status_code == 404 and ok_404:
            return {}
        if resp.status_code == 429 or resp.status_code >= 500:
            raise TransientError(f"Graph {resp.status_code}")
        if resp.status_code >= 400:
            raise PermanentError(resp.status_code, provider_error(resp.status_code, resp.text))
        return resp.json() if resp.content else {}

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


async def ms_complete_oauth(ctx: AppContext, uid: str, signal: str, code: str, verifier: str | None):
    tok = await exchange_code(ctx, MICROSOFT, code, verifier)
    rec = SecretRecord(uid=uid, signal=signal, credentials=token_credentials(tok))
    me = await GraphClient(ctx, rec).request("GET", "/me", params={"$select": "id,displayName,mail,userPrincipalName"})
    rec.credentials["ms_user_id"] = me.get("id")
    label = me.get("mail") or me.get("userPrincipalName") or me.get("displayName") or "Microsoft account"
    return rec, label


class MicrosoftOAuthMixin:
    """begin/complete connect for every Microsoft signal (different scopes per signal)."""

    scopes: list[str]

    async def begin_connect(self, ctx: AppContext, uid: str, return_to: str | None) -> ConnectResult:
        url = await start_oauth(
            ctx, MICROSOFT, uid=uid, signal=self.signal.value, scopes=self.scopes, return_to=return_to,  # type: ignore[attr-defined]
            extra={"prompt": "select_account", "response_mode": "query"},
        )
        return ConnectResult(ConnectStart(signal=self.signal, kind="oauth", auth_url=url))  # type: ignore[attr-defined]

    async def complete_oauth(self, ctx: AppContext, uid: str, code: str, verifier: str | None):
        return await ms_complete_oauth(ctx, uid, self.signal.value, code, verifier)  # type: ignore[attr-defined]


# ---- subscriptions -------------------------------------------------------------------------------
async def create_subscription(ctx: AppContext, client: GraphClient, rec: SecretRecord, *, resource: str, change_type: str):
    api = ctx.settings.api_base_url.rstrip("/")
    client_state = secrets.token_urlsafe(24)
    body = {
        "changeType": change_type,
        "notificationUrl": f"{api}/webhooks/graph",
        "lifecycleNotificationUrl": f"{api}/webhooks/graph/lifecycle",
        "resource": resource,
        "expirationDateTime": to_iso(utcnow() + timedelta(minutes=SUBSCRIPTION_MINUTES)),
        "clientState": client_state,
    }
    sub = await client.request("POST", "/subscriptions", json=body)
    expires = parse_iso(sub.get("expirationDateTime"))
    rec.subscription = {
        "id": sub["id"], "clientState": client_state, "resource": resource, "changeType": change_type,
        "expiresAt": to_iso(expires) if expires else None,
    }
    await ctx.store.put_route(
        f"graph:{sub['id']}", {"type": "graph", "uid": rec.uid, "signal": rec.signal, "clientState": client_state}
    )
    await ctx.store.put_connection(rec.uid, rec.signal, {"mode": "push", "subscriptionExpiresAt": expires, "notice": None})


async def delete_subscription(ctx: AppContext, client: GraphClient, rec: SecretRecord) -> None:
    sub_id = rec.subscription.get("id")
    if sub_id:
        try:
            await client.request("DELETE", f"/subscriptions/{sub_id}", ok_404=True)
        except Exception:
            log.warning("graph subscription delete failed (ignored)")
        await ctx.store.delete_route(f"graph:{sub_id}")
    rec.subscription = {}


async def renew_subscription(
    ctx: AppContext, client: GraphClient, rec: SecretRecord, *, resource: str, change_type: str, force: bool = False
) -> None:
    sub_id = rec.subscription.get("id")
    if sub_id and not force:
        try:
            sub = await client.request(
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
    await delete_subscription(ctx, client, rec)
    await create_subscription(ctx, client, rec, resource=resource, change_type=change_type)


class GraphPushConnector(MicrosoftOAuthMixin, Connector):
    """Outlook Mail / Outlook Calendar: Graph change notification (doorbell) -> delta query (delivery)."""

    resource: str
    change_type: str

    @abstractmethod
    async def initial_sync(self, ctx: AppContext, client: GraphClient, rec: SecretRecord, backfill: bool) -> list[CapturedItem]: ...

    @abstractmethod
    def to_item(self, uid: str, row: dict[str, Any], backfill: bool = False) -> CapturedItem | None: ...

    async def on_connected(self, ctx, conn, rec):
        client = GraphClient(ctx, rec)
        items = await self.initial_sync(ctx, client, rec, backfill=True)
        try:
            await create_subscription(ctx, client, rec, resource=self.resource, change_type=self.change_type)
        except Exception as e:  # e.g. webhook URL not reachable from Microsoft (local dev)
            log.warning("graph subscription failed; falling back to polling: %s", e)
            await switch_to_poll(ctx, rec.uid, rec.signal, str(e))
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

    async def renew(self, ctx, conn: Connection, rec, force: bool = False):
        await renew_subscription(
            ctx, GraphClient(ctx, rec), rec, resource=self.resource, change_type=self.change_type, force=force
        )

    async def disconnect(self, ctx, conn, rec):
        if rec:
            await delete_subscription(ctx, GraphClient(ctx, rec), rec)
