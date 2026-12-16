"""Device signals: Apple Siri (Shortcut) and Google Android (companion app).

Neither iOS nor Android exposes Siri history / call logs to the cloud, so capture happens on the
device and is POSTed to /v1/ingest/device with a per-user device token.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import Field

from app.connectors.base import Connector, ConnectResult
from app.core.models import Actor, ConnectStart, Kind, Model, make_item
from app.core.signals import SignalId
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
    label: str

    def setup(self, ctx, token: str) -> dict[str, Any]:
        raise NotImplementedError

    async def begin_connect(self, ctx, uid, return_to):
        from app.core.services.tokens import create_token

        # One key per device signal: making a new one switches the old one off
        for key, _ in await ctx.store.find_routes(uid, signal=self.signal.value, type_="device"):
            await ctx.store.delete_route(key)
        token, meta = await create_token(uid, "device", label=self.label, signal=self.signal.value)
        record = SecretRecord(uid=uid, signal=self.signal.value, credentials={"tokenId": meta["tokenId"]})
        start = ConnectStart(signal=self.signal, kind="device", device=self.setup(ctx, token))
        return ConnectResult(start=start, record=record, label=self.label)

    async def handle(self, ctx, conn, rec, event):
        ev = DeviceEvent.model_validate(event.get("payload") or {})
        occurred = ev.occurred_at or utcnow()
        if ev.kind == "call" and ev.call:
            c = ev.call
            who = c.name or c.number or "unknown number"
            verb = {"incoming": "Incoming call from", "outgoing": "Outgoing call to", "missed": "Missed call from",
                    "rejected": "Declined call from"}.get(c.direction, "Call with")
            ext = ev.client_id or f"call:{int(occurred.timestamp())}:{c.number}"
            return [make_item(
                user_id=rec.uid, signal=self.signal, kind=Kind.CALL, external_id=ext, title=f"{verb} {who}",
                body=f"Duration {_duration(c.duration_seconds)}" if c.duration_seconds else c.direction.title(),
                actor=Actor(name=c.name, address=c.number), occurred_at=occurred,
                metadata={"direction": c.direction, "durationSeconds": c.duration_seconds, "device": ev.device},
            )]
        text = (ev.text or "").strip()
        if not text:
            return []
        ext = ev.client_id or sha1_hex(f"{text}|{occurred.isoformat()}")
        return [make_item(
            user_id=rec.uid, signal=self.signal, kind=Kind.VOICE_NOTE, external_id=ext,
            title=text if len(text) <= 80 else text[:79] + "…", body=text,
            actor=Actor(name=ev.device or self.label), occurred_at=occurred, metadata={"device": ev.device},
        )]


class SiriConnector(DeviceConnector):
    signal = SignalId.SIRI
    label = "Siri Shortcut"

    def setup(self, ctx, token):
        api = ctx.settings.api_base_url.rstrip("/")
        return {
            "token": token,
            "ingestUrl": f"{api}/v1/ingest/device",
            "shortcutUrl": ctx.settings.siri_shortcut_url or None,
            "phrase": "Hey Siri, Capture to SignalHub",
            "steps": [
                "Open the shortcut link on your iPhone (or Mac) and tap 'Add Shortcut'.",
                "When asked, paste the token shown here (it is shown only once).",
                "Say \"Hey Siri, Capture to SignalHub\" and speak your note.",
            ],
            "request": {
                "method": "POST", "url": f"{api}/v1/ingest/device",
                "headers": {"Authorization": "Bearer <token>", "Content-Type": "application/json"},
                "body": {"signal": "siri", "kind": "voice_note", "text": "<Dictated Text>", "device": "iPhone"},
            },
        }


class AndroidConnector(DeviceConnector):
    signal = SignalId.ANDROID
    label = "Android phone"

    def setup(self, ctx, token):
        return {
            "token": token,
            "ingestUrl": f"{ctx.settings.api_base_url.rstrip('/')}/v1/ingest/device",
            "steps": [
                "Open SignalHub on your Android phone (the app stores this token automatically).",
                "Allow Phone/Call-log and Microphone permissions.",
                "Calls and voice notes now appear in your feed within seconds.",
            ],
        }
