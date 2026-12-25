# In simple words: Runs after new items are saved. Today it starts the Teams bot message. If that message fails,
# the items are still safe.

"""What happens after new items are stored: today, the message from the Teams bot.

More consumers (for example Glean's search, see glean/index_items.py) belong here too. Kept as an in-process hook for
the MVP; at scale this becomes a second Pub/Sub topic ("items-captured") with one subscription per consumer.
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
