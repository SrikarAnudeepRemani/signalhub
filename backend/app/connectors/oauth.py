"""OAuth 2.0 authorization-code flow (+PKCE), the same for every provider.

The `state` parameter is a short-lived HS256 JWT carrying only a nonce; the PKCE verifier and
return URL stay server-side (routes/oauth:{nonce}) and are single-use.
"""

# In simple words: this file is the "Sign in with Google / Microsoft / Slack" part.
#   1. start_oauth    we build the sign-in link and the user opens it
#   2. consume_state  the user comes back, and we check that the sign-in was started by us
#   3. exchange_code  we swap the one-time code for tokens (the keys to read their data)
#   4. access_token   later, we get a new token when the old one is about to expire

from __future__ import annotations

import base64
import hashlib
import secrets
from abc import abstractmethod
from dataclasses import dataclass, field
from datetime import timedelta
from typing import TYPE_CHECKING, Any, ClassVar
from urllib.parse import urlencode

import jwt

from app.connectors.base import Connector, ConnectResult
from app.core.errors import AppError, ReauthRequired, TransientError
from app.core.models import ConnectStart
from app.core.util import utcnow
from app.core.vault import SecretRecord

if TYPE_CHECKING:
    from app.core.context import AppContext

# The user has 15 minutes to finish signing in.
STATE_TTL = timedelta(minutes=15)


# The details of one sign-in company: its web addresses and which settings hold our id and secret.
@dataclass(frozen=True)
class OAuthProvider:
    """Addresses may contain settings, e.g. {settings.ms_oauth_tenant}."""

    name: str  # also the last part of our redirect address: /oauth/callback/{name}
    authorize_url: str
    token_url: str
    client_id_setting: str  # names of the fields in core/config.py
    client_secret_setting: str
    use_pkce: bool = True
    scope_param: str = "scope"
    scope_sep: str = " "
    extra: dict[str, str] = field(default_factory=dict)  # more parameters for the sign-in page

    def client_id(self, ctx: AppContext) -> str:
        return getattr(ctx.settings, self.client_id_setting)

    def client_secret(self, ctx: AppContext) -> str:
        return getattr(ctx.settings, self.client_secret_setting)

    def authorize(self, ctx: AppContext) -> str:
        return self.authorize_url.format(settings=ctx.settings)

    def token(self, ctx: AppContext) -> str:
        return self.token_url.format(settings=ctx.settings)


# The address on our server where the provider sends the user back after sign-in.
def redirect_uri(ctx: AppContext, provider: OAuthProvider) -> str:
    return f"{ctx.settings.api_base_url.rstrip('/')}/oauth/callback/{provider.name}"


# PKCE: we keep a secret (verifier) and send only its scrambled form (challenge).
# Later we show the real secret, so a stolen code is useless without it.
def _pkce_challenge(verifier: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()


# STEP 1: build the sign-in link.
async def start_oauth(
    ctx: AppContext,
    provider: OAuthProvider,
    *,
    uid: str,
    signal: str,
    scopes: list[str],
    return_to: str | None,
    create: bool = False,
) -> str:
    # Stop if this provider has not been set up on our server.
    if not provider.client_id(ctx):
        raise AppError(503, "not_configured", f"{provider.name.title()} OAuth is not configured on the server yet")
    # nonce = a random id for this one sign-in. verifier = the PKCE secret.
    nonce = secrets.token_urlsafe(16)
    verifier = secrets.token_urlsafe(48) if provider.use_pkce else None
    expires = utcnow() + STATE_TTL
    # Remember on our server who is signing in, and for which signal.
    await ctx.store.put_route(
        f"oauth:{nonce}",
        {"type": "oauth", "uid": uid, "signal": signal, "verifier": verifier, "returnTo": return_to, "create": create,
         "expiresAt": expires},
    )
    # state = a signed ticket that comes back with the user. Nobody can change it without our key.
    state = jwt.encode({"n": nonce, "s": signal, "exp": expires}, ctx.settings.state_signing_key, algorithm="HS256")
    # What we tell the provider: who we are, where to return, and what we want to read (scopes).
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
    params.update(provider.extra)
    return f"{provider.authorize(ctx)}?{urlencode(params)}"


# STEP 2: the user is back. Check the ticket and find the sign-in we saved in step 1.
async def consume_state(ctx: AppContext, state: str) -> dict[str, Any]:
    # Is the ticket really ours, and still in time?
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


# STEP 3: swap the one-time code for tokens. This goes from our server straight to the provider.
async def exchange_code(ctx: AppContext, provider: OAuthProvider, code: str, verifier: str | None) -> dict[str, Any]:
    data = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": redirect_uri(ctx, provider),
        "client_id": provider.client_id(ctx),
        "client_secret": provider.client_secret(ctx),
    }
    # Show the real PKCE secret, to prove we started this sign-in.
    if verifier:
        data["code_verifier"] = verifier
    resp = await ctx.http.post(provider.token(ctx), data=data, headers={"Accept": "application/json"})
    body = resp.json() if resp.content else {}
    # Providers report errors in different ways, so check all of them.
    if resp.status_code >= 400 or body.get("ok") is False or "error" in body:
        detail = body.get("error_description") or body.get("error") or resp.text[:200]
        raise AppError(400, "oauth_failed", f"{provider.name.title()} sign-in failed: {detail}")
    return body


# Keep only the parts of the answer we need:
#   access_token = the key we use now (short life), refresh_token = used to get a new key.
def token_credentials(tok: dict[str, Any]) -> dict[str, Any]:
    expires_in = int(tok.get("expires_in") or 0)
    return {
        "access_token": tok.get("access_token"),
        "refresh_token": tok.get("refresh_token"),
        "expires_at": (utcnow() + timedelta(seconds=expires_in)).timestamp() if expires_in else None,
        "scope": tok.get("scope"),
    }


# STEP 4: called whenever we need to read data. Gives back a token that works.
async def access_token(ctx: AppContext, provider: OAuthProvider, rec: SecretRecord) -> str:
    """Return a valid access token, refreshing (and persisting) it when close to expiry."""
    creds = rec.credentials
    token = creds.get("access_token")
    expires_at = creds.get("expires_at")
    # Still good for more than 2 minutes (or never expires)? Use it as it is.
    if token and (not expires_at or expires_at - 120 > utcnow().timestamp()):
        return token
    # Too old: we need the refresh token. Without one, the user must sign in again.
    refresh = creds.get("refresh_token")
    if not refresh:
        if token and not expires_at:
            return token
        raise ReauthRequired(f"{provider.name} session expired")
    # Ask the provider for a new access token.
    data = {
        "grant_type": "refresh_token",
        "refresh_token": refresh,
        "client_id": provider.client_id(ctx),
        "client_secret": provider.client_secret(ctx),
    }
    resp = await ctx.http.post(provider.token(ctx), data=data, headers={"Accept": "application/json"})
    tok = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}
    # The provider said no (for example, the user removed our access): sign in again.
    if resp.status_code in (400, 401) and tok.get("error") not in ("temporarily_unavailable", "server_error"):
        raise ReauthRequired(f"{provider.name} refresh rejected: {resp.text[:160]}")
    if resp.status_code != 200 or not tok.get("access_token"):  # busy or down: the stored sign-in is still good
        raise TransientError(f"{provider.name} token endpoint {resp.status_code}")
    # It worked: save the new token for next time.
    creds.update(token_credentials(tok))
    if not creds.get("refresh_token"):
        creds["refresh_token"] = refresh  # Google omits it on refresh
    await ctx.vault.save_credentials(rec)
    return creds["access_token"]


# The shared base for every signal that uses sign-in. Each one (Gmail, Slack...) fills in its own
# provider and scopes, and the steps above do the rest.
class OAuthConnector(Connector):
    """A signal the user connects in a sign-in window. It names its provider and scopes, and says who signed in."""

    provider: OAuthProvider
    scopes: list[str]
    create_scope: ClassVar[str | None] = None  # asked for only when the person wants to create something

    @abstractmethod
    async def account(self, ctx: AppContext, rec: SecretRecord, tok: dict[str, Any]) -> str:
        """A name for the connected account, such as its email address."""

    def credentials(self, tok: dict[str, Any]) -> dict[str, Any]:
        """What to keep of the provider's answer."""
        return token_credentials(tok)

    def can_create(self, rec):
        """What was really allowed. Some providers name a permission with its full address, some without."""
        allowed = {s.rsplit("/", 1)[-1].lower() for s in (rec.credentials.get("scope") or "").split()}
        return bool(self.create_scope) and self.create_scope.rsplit("/", 1)[-1].lower() in allowed

    # The user pressed Connect: make the link (step 1). Ask for the "create" permission only if needed.
    async def begin_connect(self, ctx, uid, return_to, create=False):
        scopes = [*self.scopes, self.create_scope] if create and self.create_scope else self.scopes
        url = await start_oauth(
            ctx, self.provider, uid=uid, signal=self.info.id, scopes=scopes, return_to=return_to, create=create
        )
        return ConnectResult(ConnectStart(signal=self.info.id, kind="oauth", auth_url=url))

    # The user came back: get the tokens (step 3) and find out which account it is.
    async def complete_oauth(self, ctx, uid, code, verifier):
        tok = await exchange_code(ctx, self.provider, code, verifier)
        rec = SecretRecord(uid=uid, signal=self.info.id, credentials=self.credentials(tok))
        return rec, await self.account(ctx, rec, tok)
