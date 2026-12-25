# In simple words: The two signals that come from a phone: Apple Siri (voice notes from a Shortcut) and Google
# Android (calls and voice notes from our app). The phone sends the data to us with its own key.

"""Device signals: Apple Siri (Shortcut) and Google Android (companion app).

Neither iOS nor Android exposes Siri history / call logs to the cloud, so capture happens on the
device and is POSTed to /v1/ingest/device with a per-user device token.
"""

from __future__ import annotations

from datetime import datetime
from typing import ClassVar, Literal

from pydantic import Field

from app.connectors.base import Connector, ConnectResult
from app.core.models import Actor, ConnectStart, Kind, Mode, Model
from app.core.services.tokens import create_token
from app.core.signals import Link, Setup, SignalInfo, Step
from app.core.util import sha1_hex, utcnow
from app.core.vault import SecretRecord


class CallInfo(Model):
    number: str | None = None
    name: str | None = None
    direction: Literal["incoming", "outgoing", "missed", "rejected", "unknown"] = "unknown"
    duration_seconds: int = 0


class DeviceEvent(Model):
    kind: Literal["voice_note", "call", "note"] = "voice_note"
    text: str | None = Field(default=None, max_length=10000)
    occurred_at: datetime | None = None
    client_id: str | None = Field(default=None, max_length=200)
    device: str | None = Field(default=None, max_length=100)
    call: CallInfo | None = None


def _duration(seconds: int) -> str:
    return f"{seconds // 60}m {seconds % 60:02d}s"


class DeviceConnector(Connector):
    label: ClassVar[str]  # what the key is for, and who an item is from when the device does not say

    async def begin_connect(self, ctx, uid, return_to, create=False):
        # One key per device signal: making a new one switches the old one off
        for key, _ in await ctx.store.find_routes(uid, signal=self.info.id, type_="device"):
            await ctx.store.delete_route(key)
        token, meta = await create_token(uid, "device", label=self.label, signal=self.info.id)
        url = f"{ctx.settings.api_base_url.rstrip('/')}/v1/ingest/device"
        return ConnectResult(
            start=ConnectStart(signal=self.info.id, kind="device", device={"token": token, "ingestUrl": url}),
            record=SecretRecord(uid=uid, signal=self.info.id, credentials={"tokenId": meta["tokenId"]}),
            label=self.label,
        )

    async def handle(self, ctx, conn, rec, event):
        ev = DeviceEvent.model_validate(event.get("payload") or {})
        occurred = ev.occurred_at or utcnow()
        if ev.kind == "call" and ev.call:
            c = ev.call
            who = c.name or c.number or "unknown number"
            verb = {"incoming": "Incoming call from", "outgoing": "Outgoing call to", "missed": "Missed call from",
                    "rejected": "Declined call from"}.get(c.direction, "Call with")
            ext = ev.client_id or f"call:{int(occurred.timestamp())}:{c.number}"
            return [self.item(
                rec.uid, kind=Kind.CALL, external_id=ext, title=f"{verb} {who}",
                body=f"Duration {_duration(c.duration_seconds)}" if c.duration_seconds else c.direction.title(),
                actor=Actor(name=c.name, address=c.number), occurred_at=occurred,
                metadata={"direction": c.direction, "durationSeconds": c.duration_seconds, "device": ev.device},
            )]
        text = (ev.text or "").strip()
        if not text:
            return []
        ext = ev.client_id or sha1_hex(f"{text}|{occurred.isoformat()}")
        return [self.item(
            rec.uid, kind=Kind.VOICE_NOTE, external_id=ext,
            title=text if len(text) <= 80 else text[:79] + "…", body=text,
            actor=Actor(name=ev.device or self.label), occurred_at=occurred, metadata={"device": ev.device},
        )]


class SiriConnector(DeviceConnector):
    info = SignalInfo(
        id="siri", name="Apple Siri", category="voice", provider="Apple", mode=Mode.DEVICE, connect="device",
        description="Notes you speak to Siri on iPhone or Mac",
    )
    label = "Siri Shortcut"

    def setup(self, settings):
        return Setup(
            intro="Apple does not let apps read what you ask Siri. A shortcut sends the notes you choose to speak.",
            steps=[
                Step(
                    title="Add the shortcut on your iPhone or Mac",
                    text="Open the file, choose “Add Shortcut”, and paste the key when it asks. With the same Apple "
                    "account on both devices, adding it once is enough.",
                    link=Link(label="Get the shortcut", url=settings.siri_shortcut_url or None),
                ),
                Step(
                    title="Say your first note", quote="Hey Siri, Capture to SignalHub",
                    text="Wait for Siri to listen, then say the note.",
                ),
            ],
        )


class AndroidConnector(DeviceConnector):
    info = SignalInfo(
        id="android", name="Google Android", category="voice", provider="Google", mode=Mode.DEVICE, connect="device",
        description="Phone calls and voice notes from your phone", aliases=("phone",), platform="android",
    )
    label = "Android phone"

    def setup(self, settings):
        return Setup(
            intro="SignalHub captures calls within seconds after they end, and the notes you speak in the app.",
            steps=[
                Step(
                    title="Allow calls and the microphone",
                    text="Android asks you twice. SignalHub reads who called, when, and for how long. It never records a call.",
                ),
            ],
            elsewhere="Only the app on your Android phone can read its calls. Connect it there.",
        )
