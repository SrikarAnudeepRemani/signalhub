"""Connector plugin contract. One implementation per signal; see registry.py.

Pattern: "webhook as doorbell, sync as delivery". Push notifications only *trigger* `sync()`,
which pulls everything new since a stored cursor. Scheduled polls call the same `sync()`.
Items get deterministic ids, so re-delivery never creates duplicates.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from app.core.errors import AppError
from app.core.models import CapturedItem, Connection, ConnectStart
from app.core.signals import SIGNALS, SignalId, SignalInfo
from app.core.util import utcnow
from app.core.vault import SecretRecord

if TYPE_CHECKING:
    from app.core.context import AppContext


@dataclass
class ConnectResult:
    start: ConnectStart
    record: SecretRecord | None = None  # set when the connection is complete immediately (device signals)
    label: str | None = None


class Connector(ABC):
    signal: SignalId

    @property
    def info(self) -> SignalInfo:
        return SIGNALS[self.signal]

    @abstractmethod
    async def begin_connect(self, ctx: AppContext, uid: str, return_to: str | None) -> ConnectResult: ...

    async def complete_oauth(
        self, ctx: AppContext, uid: str, code: str, verifier: str | None
    ) -> tuple[SecretRecord, str]:
        raise AppError(400, "unsupported", f"{self.info.name} does not use OAuth")

    async def complete_form(self, ctx: AppContext, uid: str, payload: dict[str, Any]) -> tuple[SecretRecord, str]:
        raise AppError(400, "unsupported", f"{self.info.name} does not use a form")

    async def on_connected(self, ctx: AppContext, conn: Connection, rec: SecretRecord) -> list[CapturedItem]:
        """Set the initial cursor, create subscriptions, optionally return a small backfill."""
        return []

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

    async def disconnect(self, ctx: AppContext, conn: Connection, rec: SecretRecord | None) -> None:
        return None


async def switch_to_poll(ctx: AppContext, uid: str, signal: str, reason: str) -> None:
    """Push could not be set up -> keep capturing via the 1-minute poll (same sync code)."""
    await ctx.store.put_connection(
        uid,
        signal,
        {"mode": "poll", "nextPollAt": utcnow(), "notice": f"Push unavailable ({reason[:120]}); polling every minute."},
    )
