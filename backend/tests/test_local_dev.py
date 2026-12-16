"""Local-testing switches: mode toggles and the in-process scheduler."""

import asyncio

from app.core.config import Settings
from app.core.services import pipeline
from app.core.services.local_scheduler import run_local_scheduler


def test_mode_toggles_default_from_local_mode():
    offline = Settings(local_mode=True)
    assert not offline.pubsub_enabled and not offline.kms_enabled
    cloud = Settings(local_mode=False)
    assert cloud.pubsub_enabled and cloud.kms_enabled
    hybrid = Settings(local_mode=False, use_pubsub=False)  # real Firebase + KMS, events processed in-process
    assert not hybrid.pubsub_enabled and hybrid.kms_enabled


async def test_local_scheduler_runs_poll_and_renew(monkeypatch, ctx):
    calls: list[str] = []

    async def fake_poll():
        calls.append("poll")
        return 0

    async def fake_renew():
        calls.append("renew")
        return 0

    monkeypatch.setattr(pipeline, "run_poll_job", fake_poll)
    monkeypatch.setattr(pipeline, "run_renew_job", fake_renew)
    stop = asyncio.Event()
    task = asyncio.create_task(run_local_scheduler(stop, poll_seconds=0.01, renew_every=2))
    await asyncio.sleep(0.1)
    stop.set()
    await task
    assert calls.count("poll") >= 3 and "renew" in calls
