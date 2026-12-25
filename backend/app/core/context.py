# In simple words: Creates the shared objects once, such as the database, the queue and the web client. Every
# other file takes them from here.

"""Process-wide application context (dependency container)."""

from __future__ import annotations

from dataclasses import dataclass

import httpx

from app.core.bus import Bus, InlineBus, PubSubBus
from app.core.config import Settings
from app.core.crypto import KmsCrypto, LocalCrypto
from app.core.store import FirestoreStore, MemoryStore, Store
from app.core.vault import SecretVault


@dataclass
class AppContext:
    settings: Settings
    store: Store
    vault: SecretVault
    bus: Bus
    http: httpx.AsyncClient


_ctx: AppContext | None = None


def get_ctx() -> AppContext:
    if _ctx is None:
        raise RuntimeError("AppContext not initialised")
    return _ctx


def set_ctx(ctx: AppContext | None) -> None:
    global _ctx
    _ctx = ctx


def build_ctx(settings: Settings, *, http: httpx.AsyncClient | None = None) -> AppContext:
    http = http or httpx.AsyncClient(
        timeout=httpx.Timeout(20.0, connect=10.0), headers={"User-Agent": "SignalHub/0.1"}
    )
    if settings.local_mode:
        store: Store = MemoryStore()
        crypto = LocalCrypto(settings.local_encryption_key)
        bus: Bus = InlineBus()
    else:
        import firebase_admin

        if not firebase_admin._apps:
            firebase_admin.initialize_app(options={"projectId": settings.gcp_project_id})
        store = FirestoreStore(settings.gcp_project_id)
        crypto = KmsCrypto(settings.kms_key) if settings.kms_enabled else LocalCrypto(settings.local_encryption_key)
        bus = PubSubBus(settings.gcp_project_id, settings.pubsub_topic) if settings.pubsub_enabled else InlineBus()
    return AppContext(settings=settings, store=store, vault=SecretVault(store, crypto), bus=bus, http=http)


async def init_ctx(settings: Settings) -> AppContext:
    ctx = build_ctx(settings)
    set_ctx(ctx)
    return ctx


async def close_ctx() -> None:
    if _ctx is not None:
        await _ctx.http.aclose()
    set_ctx(None)
