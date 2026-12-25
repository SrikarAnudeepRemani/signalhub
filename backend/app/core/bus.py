# In simple words: Puts events in the queue. In the cloud the queue is Pub/Sub, so the API answers fast and the
# worker does the slow part later. For local work the event runs in the same program.

"""Event bus port: Pub/Sub in production, in-process in local mode.

Event shape: {"type": "webhook"|"poll"|"device"|"connected"|"renew", "uid", "signal", "payload"?}
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, Protocol

log = logging.getLogger(__name__)


class Bus(Protocol):
    async def publish(self, event: dict[str, Any]) -> None: ...


class PubSubBus:
    def __init__(self, project: str, topic: str) -> None:
        from google.cloud import pubsub_v1

        self._publisher = pubsub_v1.PublisherClient()
        self._topic = self._publisher.topic_path(project, topic)

    async def publish(self, event: dict[str, Any]) -> None:
        data = json.dumps(event, default=str).encode()
        future = self._publisher.publish(
            self._topic, data, type=str(event.get("type", "")), signal=str(event.get("signal", ""))
        )
        await asyncio.to_thread(future.result, 30)


class InlineBus:
    """Processes events in-process (local dev + tests). Mirrors Pub/Sub push semantics."""

    def __init__(self) -> None:
        self.published: list[dict[str, Any]] = []
        self.raise_errors = False

    async def publish(self, event: dict[str, Any]) -> None:
        from app.core.services.pipeline import process_event

        event = json.loads(json.dumps(event, default=str))  # same serialization as Pub/Sub
        self.published.append(event)
        try:
            await process_event(event)
        except Exception:
            log.exception("inline event processing failed")
            if self.raise_errors:
                raise
