"""Device ingest: Siri Shortcut and the Android app POST captured voice notes / calls here."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends

from app.connectors.device import DeviceEvent
from app.core.auth import Principal, current_principal
from app.core.context import get_ctx
from app.core.errors import AppError
from app.core.signals import SIGNALS, SignalId

router = APIRouter(tags=["ingest"])


class IngestBody(DeviceEvent):
    signal: Literal["siri", "android"]


@router.post("/v1/ingest/device", status_code=202)
async def ingest(body: IngestBody, p: Principal = Depends(current_principal)):
    if p.via == "device" and p.signal != body.signal:
        raise AppError(403, "wrong_signal", f"This token belongs to {p.signal}, not {body.signal}")
    ctx = get_ctx()
    conn = await ctx.store.get_connection(p.uid, body.signal)
    if not conn or conn.get("status") != "connected":
        raise AppError(409, "not_connected", f"Connect {SIGNALS[SignalId(body.signal)].name} in SignalHub first")
    payload = body.model_dump(by_alias=True, mode="json", exclude={"signal"}, exclude_none=True)
    await ctx.bus.publish({"type": "device", "uid": p.uid, "signal": body.signal, "payload": payload})
    return {"accepted": True}
