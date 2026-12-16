"""Fan-out hook after new items are stored (Teams proactive cards, Glean indexing).

Kept as an in-process hook for the MVP; at scale this becomes a second Pub/Sub topic
("items-captured") with one subscription per consumer.
"""

from __future__ import annotations

import logging

from app.core.context import AppContext
from app.core.models import CapturedItem

log = logging.getLogger(__name__)


async def fanout(ctx: AppContext, uid: str, items: list[CapturedItem]) -> None:
    try:
        from app.api.teams_notify import notify_new_items

        await notify_new_items(ctx, uid, items)
    except Exception:  # notifications must never break ingestion
        log.exception("teams notification failed")
