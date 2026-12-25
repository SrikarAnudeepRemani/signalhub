# In simple words: The rules every signal must follow: connect, sync (get what is new), renew and disconnect. A
# push message only tells us that something changed; sync() then gets the new items. If push cannot be set up,
# we check every minute instead.

"""The connector contract: one class per signal, listed in registry.py.

Pattern: "webhook as doorbell, sync as delivery". Push notifications only *trigger* `sync()`, which pulls
everything new since a stored cursor. Scheduled polls call the same `sync()`. Items get deterministic ids,
so re-delivery never creates duplicates.
"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any, ClassVar

from fastapi import APIRouter

from app.core.errors import AppError
from app.core.models import CapturedItem, Connection, ConnectStart, Kind, Mode, make_item
from app.core.signals import Setup, SignalInfo
from app.core.util import utcnow
from app.core.vault import SecretRecord

if TYPE_CHECKING:
    from app.core.config import Settings
    from app.core.context import AppContext

log = logging.getLogger(__name__)


@dataclass
class ConnectResult:
    start: ConnectStart
    record: SecretRecord | None = None  # set when the connection is complete immediately (device signals)
    label: str | None = None


class Connector(ABC):
    info: ClassVar[SignalInfo]
    webhooks: ClassVar[APIRouter | None] = None  # the provider's webhook addresses, checks included

    def setup(self, settings: Settings) -> Setup | None:
        """The connect page, for signals that need more than a sign-in window."""
        return None

    def item(self, uid: str, *, kind: Kind, external_id: str, title: str, occurred_at: datetime | None, **more: Any) -> CapturedItem:
        return make_item(
            user_id=uid, signal=self.info.id, category=self.info.category, kind=kind, external_id=external_id,
            title=title, occurred_at=occurred_at, **more,
        )

    def account_id(self, rec: SecretRecord) -> str | None:
        """The provider's own id of the person who signed in. Nobody can choose it, unlike an email address."""
        return None

    def can_create(self, rec: SecretRecord) -> bool:
        """Did the person allow adding things to this signal, not only reading it?"""
        return False

    # ---- connecting ---------------------------------------------------------------------------------
    @abstractmethod
    async def begin_connect(
        self, ctx: AppContext, uid: str, return_to: str | None, create: bool = False
    ) -> ConnectResult:
        """`create`: also ask for the permission to add things. Only for signals whose info says what they create."""

    async def complete_oauth(
        self, ctx: AppContext, uid: str, code: str, verifier: str | None
    ) -> tuple[SecretRecord, str]:
        raise AppError(400, "unsupported", f"{self.info.name} does not use OAuth")

    async def complete_form(self, ctx: AppContext, uid: str, payload: dict[str, Any]) -> tuple[SecretRecord, str]:
        raise AppError(400, "unsupported", f"{self.info.name} does not use a form")

    async def on_connected(self, ctx: AppContext, conn: Connection, rec: SecretRecord) -> list[CapturedItem]:
        """Set the initial cursor, create subscriptions, optionally return a small backfill."""
        return []

    async def disconnect(self, ctx: AppContext, conn: Connection, rec: SecretRecord | None) -> None:
        return None

    # ---- capturing ----------------------------------------------------------------------------------
    async def sync(self, ctx: AppContext, conn: Connection, rec: SecretRecord) -> list[CapturedItem]:
        """Pull everything new since rec.cursor and advance the cursor."""
        return []

    async def handle(
        self, ctx: AppContext, conn: Connection, rec: SecretRecord, event: dict[str, Any]
    ) -> list[CapturedItem]:
        """Process a webhook/poll/device event. Default: the event is just a doorbell -> sync."""
        return await self.sync(ctx, conn, rec)

    async def renew(self, ctx: AppContext, conn: Connection, rec: SecretRecord, force: bool = False) -> None:
        return None


class PushConnector(Connector):
    """A provider that notifies us once we subscribe, and has to be asked again before that expires."""

    @abstractmethod
    async def subscribe(self, ctx: AppContext, rec: SecretRecord) -> None:
        """Create the subscription, fill `rec.subscription` and call `remember()`."""

    @abstractmethod
    async def unsubscribe(self, ctx: AppContext, rec: SecretRecord) -> None: ...

    async def start_push(self, ctx: AppContext, rec: SecretRecord) -> None:
        """Subscribe. If that fails (refused, or we cannot be reached), check every minute with the same sync."""
        try:
            if rec.subscription:  # signed in again, or this event is delivered a second time
                await self.unsubscribe(ctx, rec)
            await self.subscribe(ctx, rec)
        except Exception as e:
            log.warning("%s: no push, polling instead: %s", self.info.id, e)
            await ctx.store.put_connection(
                rec.uid, rec.signal,
                {"mode": Mode.POLL.value, "nextPollAt": utcnow(),
                 "notice": f"Push unavailable ({str(e)[:120]}); polling every minute."},
            )

    async def remember(self, ctx: AppContext, rec: SecretRecord, key: str, expires: datetime | None, **secret: str) -> None:
        """The webhook finds the user by `key`, and checks that the provider repeats `secret`."""
        await ctx.store.put_route(key, {"type": key.split(":")[0], "uid": rec.uid, "signal": rec.signal, **secret})
        await ctx.store.put_connection(
            rec.uid, rec.signal, {"mode": Mode.PUSH.value, "subscriptionExpiresAt": expires, "notice": None}
        )

    async def renew(self, ctx, conn, rec, force=False):
        await self.unsubscribe(ctx, rec)
        await self.subscribe(ctx, rec)

    async def disconnect(self, ctx, conn, rec):
        if rec:
            await self.unsubscribe(ctx, rec)
