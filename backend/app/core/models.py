# In simple words: The shape of our data. A message, an email, a call and an event all become the same kind of
# item. The item ID is made from the signal and the provider's own ID, so the same item is never saved twice.

"""Canonical data model. Stored in Firestore and returned by the API in camelCase."""

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal
from uuid import uuid4

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

from app.core.util import ensure_utc, sha1_hex, truncate, utcnow


class Model(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, use_enum_values=True)

    def to_doc(self) -> dict[str, Any]:
        """Firestore document (camelCase keys, native datetimes)."""
        return self.model_dump(by_alias=True, mode="python")


class Mode(StrEnum):
    PUSH = "push"  # the provider calls our webhook (doorbell) -> we sync from a cursor
    POLL = "poll"  # Cloud Scheduler triggers a cursor-based sync every minute
    DEVICE = "device"  # the phone posts what it captured to /v1/ingest/device


class Kind(StrEnum):
    MESSAGE = "message"
    EMAIL = "email"
    EVENT = "event"
    VOICE_NOTE = "voice_note"
    CALL = "call"


MUTABLE_KINDS = {Kind.EVENT}  # calendar events change after capture -> upsert; others are immutable


class ConnectionStatus(StrEnum):
    PENDING = "pending"
    CONNECTED = "connected"
    ERROR = "error"
    DISCONNECTED = "disconnected"


class Actor(Model):
    name: str | None = None
    address: str | None = None


class CapturedItem(Model):
    id: str
    user_id: str
    signal: str
    category: str
    kind: Kind
    title: str
    body: str = ""
    actor: Actor | None = None
    occurred_at: datetime
    captured_at: datetime
    latency_ms: int | None = None  # capturedAt - occurredAt (None for backfilled history)
    backfill: bool = False
    external_id: str
    source_url: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class Connection(Model):
    user_id: str
    signal: str
    category: str
    mode: Mode
    status: ConnectionStatus = ConnectionStatus.DISCONNECTED
    account_label: str | None = None
    connected_at: datetime | None = None
    disconnected_at: datetime | None = None
    last_event_at: datetime | None = None
    last_sync_at: datetime | None = None
    item_count: int = 0
    avg_latency_ms: int | None = None
    last_error: str | None = None
    notice: str | None = None  # informational, e.g. "push unavailable; polling every minute"
    next_poll_at: datetime | None = None
    subscription_expires_at: datetime | None = None
    can_create: bool = False  # the person allowed adding things to it, not only reading


class EventDraft(Model):
    """An event to add to someone's calendar. The times are exact moments, the time zone says how to show them."""

    title: str
    start: AwareDatetime
    end: AwareDatetime
    time_zone: str = "UTC"
    guests: list[str] = Field(default_factory=list)
    location: str | None = None
    notes: str | None = None
    video: bool = False
    client_id: str = Field(default_factory=lambda: uuid4().hex)  # the same one when a request is sent again


class User(Model):
    uid: str
    email: str
    display_name: str | None = None
    created_at: datetime


class FormField(Model):
    name: str
    label: str
    type: Literal["text", "email", "password", "number"] = "text"
    placeholder: str | None = None
    help: str | None = None
    required: bool = True


class ConnectStart(Model):
    """What the client must do next to finish connecting a signal."""

    signal: str
    kind: Literal["oauth", "form", "device", "done"]
    auth_url: str | None = None
    fields: list[FormField] | None = None
    device: dict[str, Any] | None = None
    message: str | None = None


def make_item(
    *,
    user_id: str,
    signal: str,
    category: str,
    kind: Kind,
    external_id: str,
    title: str,
    occurred_at: datetime | None,
    body: str = "",
    actor: Actor | None = None,
    source_url: str | None = None,
    metadata: dict[str, Any] | None = None,
    backfill: bool = False,
) -> CapturedItem:
    """Connectors call this through `Connector.item()`, which fills in the signal and its category."""
    now = utcnow()
    occurred = ensure_utc(occurred_at) if occurred_at else now
    latency = None if backfill else max(0, int((now - occurred).total_seconds() * 1000))
    if latency is not None and latency > 3_600_000:  # older than 1h = history, not a live capture
        backfill, latency = True, None
    return CapturedItem(
        id=f"{signal}_{sha1_hex(external_id)}",
        user_id=user_id,
        signal=signal,
        category=category,
        kind=kind,
        title=truncate(title or "(untitled)", 300),
        body=truncate(body, 2000),
        actor=actor,
        occurred_at=occurred,
        captured_at=now,
        latency_ms=latency,
        backfill=backfill,
        external_id=external_id,
        source_url=source_url,
        metadata=metadata or {},
    )
