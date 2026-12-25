# In simple words: Receives voice notes and calls from Siri and Android. It checks the key and the connection,
# then puts the item in the queue. The worker saves it.

"""Device ingest: shortcuts and the phone app POST what they captured (voice notes, calls) here."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.connectors.device import DeviceEvent
from app.connectors.registry import get_connector
from app.core.auth import Principal, current_principal
from app.core.context import get_ctx
from app.core.errors import AppError
from app.core.models import Mode
from app.core.util import utcnow

router = APIRouter(tags=["ingest"])


class IngestBody(DeviceEvent):
    signal: str | None = None  # a device key already belongs to one signal


@router.post("/v1/ingest/device", status_code=202)
async def ingest(body: IngestBody, p: Principal = Depends(current_principal)):
    signal = body.signal or p.signal
    if not signal:
        raise AppError(400, "missing_signal", "Say which signal this item belongs to")
    info = get_connector(signal).info
    if info.mode != Mode.DEVICE:
        raise AppError(400, "not_a_device_signal", f"{info.name} does not take items from a device")
    if p.via == "device" and p.signal != signal:
        raise AppError(403, "wrong_signal", f"This token belongs to {p.signal}, not {signal}")
    ctx = get_ctx()
    conn = await ctx.store.get_connection(p.uid, signal)
    if not conn or conn.get("status") != "connected":
        raise AppError(409, "not_connected", f"Connect {info.name} in SignalHub first")
    # Set here and not in the worker: a repeated delivery must give the same time, because the item id contains it
    body.occurred_at = body.occurred_at or utcnow()
    payload = body.model_dump(by_alias=True, mode="json", exclude={"signal"}, exclude_none=True)
    await ctx.bus.publish({"type": "device", "uid": p.uid, "signal": signal, "payload": payload})
    return {"accepted": True}
