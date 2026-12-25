# In simple words: Builds the private server. It does the background work, and people cannot reach it from the
# internet.

"""Private worker service: Pub/Sub push consumer + Cloud Scheduler jobs."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.core.config import get_settings
from app.core.context import close_ctx, init_ctx
from app.core.logging import setup_logging
from app.worker.routes import router


def create_worker_app() -> FastAPI:
    settings = get_settings()
    setup_logging(settings.log_level, json_logs=not settings.local_mode)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        await init_ctx(settings)
        yield
        await close_ctx()

    app = FastAPI(title="SignalHub Worker", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.include_router(router)

    @app.get("/health")
    async def health():
        return {"ok": True, "service": "worker"}

    return app
