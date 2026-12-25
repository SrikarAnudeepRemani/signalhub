# In simple words: Sends our requests to Google, Microsoft and Slack. It adds the user's token and sorts the
# errors: sign in again (401), try again later (429 or 5xx), or a permanent problem.

"""One API client for every provider: it adds the user's token and turns answers into errors the pipeline understands."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, ClassVar

from app.connectors.oauth import OAuthProvider, access_token
from app.core.errors import PermanentError, ReauthRequired, TransientError
from app.core.util import provider_error
from app.core.vault import SecretRecord

if TYPE_CHECKING:
    from app.core.context import AppContext


class ApiClient:
    name: ClassVar[str]
    base_url: ClassVar[str]
    provider: ClassVar[OAuthProvider]
    errors: ClassVar[dict[int, type[Exception]]] = {}  # status codes that mean something special here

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
        data: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
        ok_404: bool = False,
    ) -> dict[str, Any]:
        url = path if path.startswith("https://") else f"{self.base_url}{path}"
        token = await access_token(self.ctx, self.provider, self.rec)
        resp = await self.ctx.http.request(
            method, url, params=params, json=json, data=data,
            headers={"Authorization": f"Bearer {token}", "Accept": "application/json", **(headers or {})},
        )
        status = resp.status_code
        if status == 401:
            raise ReauthRequired(f"{self.name} rejected the access token")
        if status == 404 and ok_404:
            return {}
        if status in self.errors:
            raise self.errors[status]()
        if status == 429 or status >= 500:
            raise TransientError(f"{self.name} {status}")
        if status >= 400:
            raise PermanentError(status, provider_error(status, resp.text))
        return resp.json() if resp.content else {}
