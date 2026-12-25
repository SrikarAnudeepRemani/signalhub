# In simple words: The Google code that Gmail and Google Calendar share: the sign-in, finding out who signed in,
# and giving the access back when the user disconnects.

"""What every Google signal shares: the sign-in, who signed in, and giving the access back."""

from __future__ import annotations

import logging
from typing import Any, ClassVar

import jwt

from app.connectors.oauth import OAuthConnector, OAuthProvider, token_credentials
from app.core.errors import AppError

log = logging.getLogger(__name__)

GOOGLE = OAuthProvider(
    "google",
    authorize_url="https://accounts.google.com/o/oauth2/v2/auth",
    token_url="https://oauth2.googleapis.com/token",
    client_id_setting="google_oauth_client_id",
    client_secret_setting="google_oauth_client_secret",
    extra={"access_type": "offline", "prompt": "consent", "include_granted_scopes": "true"},
)


def _claims(tok: dict[str, Any]) -> dict[str, Any]:
    """Received directly from Google's token endpoint over TLS, so checking the signature adds nothing."""
    return jwt.decode(tok["id_token"], options={"verify_signature": False}) if tok.get("id_token") else {}


class GoogleConnector(OAuthConnector):
    provider = GOOGLE
    read_scope: ClassVar[str]  # the permission this signal cannot work without
    permission: ClassVar[tuple[str, str]]  # its name, and what the box on Google's page lets SignalHub see

    @property
    def scopes(self) -> list[str]:
        return ["openid", "email", self.read_scope]

    def credentials(self, tok):
        if tok.get("scope") and self.read_scope not in tok["scope"].split():  # Google lets users untick each box
            name, seen = self.permission
            raise AppError(400, "missing_permission", f"{name} access was not allowed. Click Connect again and tick "
                           f"the box that lets SignalHub see {seen}.")
        return token_credentials(tok) | {"account": _claims(tok).get("sub")}

    def account_id(self, rec):
        return rec.credentials.get("account")

    async def account(self, ctx, rec, tok):
        return _claims(tok).get("email") or "Google account"

    async def _still_needed(self, ctx, rec) -> bool:
        """Google has one permission per person and app. Revoking it would also end the person's other Google signals."""
        from app.connectors.registry import CONNECTORS  # the registry imports this module

        for signal, other in CONNECTORS.items():
            if signal == rec.signal or not isinstance(other, GoogleConnector):
                continue
            found = await ctx.vault.load(rec.uid, signal)
            if found:
                mine, theirs = self.account_id(rec), other.account_id(found)
                if not mine or not theirs or mine == theirs:  # sign-ins from before this was stored: assume the same
                    return True
        return False

    async def disconnect(self, ctx, conn, rec):
        await super().disconnect(ctx, conn, rec)
        token = rec and (rec.credentials.get("refresh_token") or rec.credentials.get("access_token"))
        if token and not await self._still_needed(ctx, rec):
            try:
                await ctx.http.post("https://oauth2.googleapis.com/revoke", data={"token": token})
            except Exception:
                log.warning("google token revoke failed (ignored)")
