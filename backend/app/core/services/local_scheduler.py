# In simple words: The timer for my own computer. In the cloud, Cloud Scheduler does this job.

"""In-process stand-in for Cloud Scheduler, used only for local testing (LOCAL_SCHEDULER=1).

In the cloud, Cloud Scheduler calls the private worker's /jobs/poll (every minute) and /jobs/renew
(every 15 minutes). Locally there is no scheduler, so this loop runs the same two jobs.
"""

from __future__ import annotations

import asyncio
import logging

from app.core.services import pipeline

log = logging.getLogger(__name__)


async def run_local_scheduler(stop: asyncio.Event, poll_seconds: float = 60, renew_every: int = 15) -> None:
    tick = 0
    log.info("local scheduler started (poll every %ss)", poll_seconds)
    while not stop.is_set():
        try:
            polled = await pipeline.run_poll_job()
            renewed = await pipeline.run_renew_job() if tick % renew_every == 0 else 0
            if polled or renewed:
                log.info("local scheduler: polled=%s renewed=%s", polled, renewed)
        except Exception:
            log.exception("local scheduler tick failed")
        tick += 1
        try:
            await asyncio.wait_for(stop.wait(), timeout=poll_seconds)
        except TimeoutError:
            pass
