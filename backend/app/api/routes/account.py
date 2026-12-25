# In simple words: The account addresses of our API: register, profile, delete account, and personal keys for AI
# assistants.

"""Registration, profile, account deletion and personal API tokens."""

from __future__ import annotations

import re

from fastapi import APIRouter, Depends
from pydantic import Field, field_validator

from app.core.auth import Principal, app_user
from app.core.errors import AppError
from app.core.models import Model
from app.core.services import tokens, users

router = APIRouter(tags=["account"])
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class RegisterBody(Model):
    email: str = Field(max_length=254)
    password: str = Field(min_length=8, max_length=128)
    display_name: str | None = Field(default=None, max_length=100)

    @field_validator("email")
    @classmethod
    def _valid_email(cls, v: str) -> str:
        if not _EMAIL.match(v.strip()):
            raise ValueError("invalid email")
        return v.strip().lower()


class TokenBody(Model):
    label: str = Field(default="MCP / AI assistant", max_length=80)


def _interactive(p: Principal) -> None:
    if p.via not in ("firebase", "dev"):
        raise AppError(403, "forbidden", "Sign in to the SignalHub app to manage your account")


@router.post("/v1/auth/register", status_code=201)
async def register(body: RegisterBody):
    user = await users.register(body.email, body.password, body.display_name)
    return {"uid": user.uid, "email": user.email}


@router.get("/v1/me")
async def me(p: Principal = Depends(app_user)):
    doc = await users.ensure_user(p)
    return {"uid": p.uid, "email": doc.get("email"), "displayName": doc.get("displayName"), "via": p.via}


@router.delete("/v1/me")
async def delete_me(p: Principal = Depends(app_user)):
    _interactive(p)
    await users.delete_account(p.uid)
    return {"deleted": True}


@router.post("/v1/tokens", status_code=201)
async def create_pat(body: TokenBody, p: Principal = Depends(app_user)):
    _interactive(p)
    token, meta = await tokens.create_token(p.uid, "pat", body.label)
    return {"token": token, "id": meta["tokenId"], "label": meta["label"], "note": "Shown once - store it safely."}


@router.get("/v1/tokens")
async def list_pats(p: Principal = Depends(app_user)):
    return {"tokens": await tokens.list_tokens(p.uid, "pat")}


@router.delete("/v1/tokens/{token_id}")
async def revoke_pat(token_id: str, p: Principal = Depends(app_user)):
    _interactive(p)
    if not await tokens.revoke_token(p.uid, token_id):
        raise AppError(404, "not_found", "Token not found")
    return {"revoked": token_id}
