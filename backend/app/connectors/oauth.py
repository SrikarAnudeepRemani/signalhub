"""Generic OAuth 2.0 authorization-code flow (+PKCE) shared by Slack, Microsoft and Google.

The `state` parameter is a short-lived HS256 JWT carrying only a nonce; the PKCE verifier and
return URL stay server-side (routes/oauth:{nonce}) and are single-use.
"""

from __future__ import annotations

import base64
import hashlib
import secrets
from dataclasses import dataclass
from datetime import timedelta
from typing import TYPE_CHECKING, Any
from urllib.parse import urlencode

import jwt

from app.core.errors import AppError, ReauthRequired, TransientError
from app.core.util import utcnow
from app.core.vault import SecretRecord

if TYPE_CHECKING:
    from app.core.context import AppContext

STATE_TTL = timedelta(minutes=15)


@dataclass(frozen=True)
class OAuthProvider:
    name: str
    authorize_url: str
    token_url: str
    use_pkce: bool
    scope_param: str = "scope"
    scope_sep: str = " "

    def client_id(self, ctx: AppContext) -> str:
        s = ctx.settings
        return {"slack": s.slack_client_id, "microsoft": s.ms_client_id, "google": s.google_oauth_client_id}[self.name]

    def client_secret(self, ctx: AppContext) -> str:
        s = ctx.settings
        return {
            "slack": s.slack_client_secret,
            "microsoft": s.ms_client_secret,
            "google": s.google_oauth_client_secret,
        }[self.name]

    def authorize(self, ctx: AppContext) -> str:
        return self.authorize_url.format(tenant=ctx.settings.ms_oauth_tenant)

    def token(self, ctx: AppContext) -> str:
        return self.token_url.format(tenant=ctx.settings.ms_oauth_tenant)


SLACK = OAuthProvider(
    "slack", "https://slack.com/oauth/v2/authorize", "https://slack.com/api/oauth.v2.access",
    use_pkce=False, scope_param="user_scope", scope_sep=",",
)
MICROSOFT = OAuthProvider(
    "microsoft",
    "https://login.microsoftonline.com/{tenant}/oauth2/v2.0/authorize",
    "https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token",
    use_pkce=True,
)
GOOGLE = OAuthProvider(
    "google", "https://accounts.google.com/o/oauth2/v2/auth", "https://oauth2.googleapis.com/token", use_pkce=True
)
PROVIDERS = {p.name: p for p in (SLACK, MICROSOFT, GOOGLE)}


def redirect_uri(ctx: AppContext, provider: OAuthProvider) -> str:
    return f"{ctx.settings.api_base_url.rstrip('/')}/oauth/callback/{provider.name}"


def _pkce_challenge(verifier: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()


async def start_oauth(
    ctx: AppContext,
    provider: OAuthProvider,
    *,
    uid: str,
    signal: str,
    scopes: list[str],
    return_to: str | None,
    extra: dict[str, str] | None = None,
) -> str:
    if not provider.client_id(ctx):
        raise AppError(503, "not_configured", f"{provider.name.title()} OAuth is not configured on the server yet")
    nonce = secrets.token_urlsafe(16)
    verifier = secrets.token_urlsafe(48) if provider.use_pkce else None
    expires = utcnow() + STATE_TTL
    await ctx.store.put_route(
        f"oauth:{nonce}",
        {"type": "oauth", "uid": uid, "signal": signal, "verifier": verifier, "returnTo": return_to, "expiresAt": expires},
    )
    state = jwt.encode({"n": nonce, "s": signal, "exp": expires}, ctx.settings.state_signing_key, algorithm="HS256")
    params: dict[str, str] = {
        "client_id": provider.client_id(ctx),
        "redirect_uri": redirect_uri(ctx, provider),
        "response_type": "code",
        provider.scope_param: provider.scope_sep.join(scopes),
        "state": state,
    }
    if verifier:
        params["code_challenge"] = _pkce_challenge(verifier)
        params["code_challenge_method"] = "S256"
    params.update(extra or {})
    return f"{provider.authorize(ctx)}?{urlencode(params)}"


async def consume_state(ctx: AppContext, state: str) -> dict[str, Any]:
    try:
        claims = jwt.decode(state, ctx.settings.state_signing_key, algorithms=["HS256"])
    except jwt.PyJWTError as e:
        raise AppError(400, "bad_state", "The sign-in link is invalid or expired. Please try connecting again.") from e
    key = f"oauth:{claims['n']}"
    record = await ctx.store.get_route(key)
    if not record:
        raise AppError(400, "bad_state", "This sign-in link was already used or has expired.")
    await ctx.store.delete_route(key)  # single use
    return record


async def exchange_code(ctx: AppContext, provider: OAuthProvider, code: str, verifier: str | None) -> dict[str, Any]:
    data = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": redirect_uri(ctx, provider),
        "client_id": provider.client_id(ctx),
        "client_secret": provider.client_secret(ctx),
    }
    if verifier:
        data["code_verifier"] = verifier
    resp = await ctx.http.post(provider.token(ctx), data=data, headers={"Accept": "application/json"})
    body = resp.json() if resp.content else {}
    if resp.status_code >= 400 or body.get("ok") is False or "error" in body:
        detail = body.get("error_description") or body.get("error") or resp.text[:200]
        raise AppError(400, "oauth_failed", f"{provider.name.title()} sign-in failed: {detail}")
    return body


def token_credentials(tok: dict[str, Any]) -> dict[str, Any]:
    expires_in = int(tok.get("expires_in") or 0)
    return {
        "access_token": tok.get("access_token"),
        "refresh_token": tok.get("refresh_token"),
        "expires_at": (utcnow() + timedelta(seconds=expires_in)).timestamp() if expires_in else None,
        "scope": tok.get("scope"),
    }


async def access_token(ctx: AppContext, provider: OAuthProvider, rec: SecretRecord) -> str:
    """Return a valid access token, refreshing (and persisting) it when close to expiry."""
    creds = rec.credentials
    token = creds.get("access_token")
    expires_at = creds.get("expires_at")
    if token and (not expires_at or expires_at - 120 > utcnow().timestamp()):
        return token
    refresh = creds.get("refresh_token")
    if not refresh:
        if token and not expires_at:
            return token
        raise ReauthRequired(f"{provider.name} session expired")
    data = {
        "grant_type": "refresh_token",
        "refresh_token": refresh,
        "client_id": provider.client_id(ctx),
        "client_secret": provider.client_secret(ctx),
    }
    resp = await ctx.http.post(provider.token(ctx), data=data, headers={"Accept": "application/json"})
    if resp.status_code in (400, 401):
        raise ReauthRequired(f"{provider.name} refresh rejected: {resp.text[:160]}")
    if resp.status_code >= 500:
        raise TransientError(f"{provider.name} token endpoint {resp.status_code}")
    tok = resp.json()
    creds.update(token_credentials(tok))
    if not creds.get("refresh_token"):
        creds["refresh_token"] = refresh  # Google omits it on refresh
    await ctx.vault.save(rec)
    return creds["access_token"]
