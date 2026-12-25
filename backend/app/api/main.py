# In simple words: Builds the public server. It joins the REST API, the provider webhooks, the Teams bot and the
# tools for AI assistants into one app.

"""Public API service: REST + OAuth callbacks + webhooks + device ingest + Teams bot + MCP server."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import mcp_server
from app.api.routes import account, ingest, oauth, signals
from app.api.teams_bot import attach_teams_bot
from app.connectors.registry import SIGNALS, names, webhook_routers
from app.core.config import get_settings
from app.core.context import close_ctx, init_ctx
from app.core.errors import AppError
from app.core.logging import setup_logging

DESCRIPTION = f"SignalHub captures {len(SIGNALS)} signals in near real time into one store: {names()}."


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(_: Request, exc: AppError):
        return JSONResponse({"error": {"code": exc.code, "message": exc.message}}, status_code=exc.status)


def create_api_app() -> FastAPI:
    settings = get_settings()
    setup_logging(settings.log_level, json_logs=not settings.local_mode)
    holder: dict = {}

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        await init_ctx(settings)
        bot = holder.get("bot")
        if bot is not None:
            await bot.initialize()  # registers POST /api/messages (Bot Framework JWT validation built in)
        stop, scheduler = asyncio.Event(), None
        if settings.local_scheduler:  # local testing only; in the cloud Cloud Scheduler calls the worker
            from app.core.services.local_scheduler import run_local_scheduler

            scheduler = asyncio.create_task(run_local_scheduler(stop, settings.poll_interval_seconds))
        try:
            async with mcp_server.mcp.session_manager.run():
                yield
        finally:
            stop.set()
            if scheduler:
                await scheduler
            await close_ctx()

    app = FastAPI(title="SignalHub API", version="0.1.0", description=DESCRIPTION, lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["*"],
        allow_headers=["Authorization", "Content-Type"], allow_credentials=False,
    )
    install_error_handlers(app)
    for router in (account.router, signals.router, ingest.router, oauth.router):
        app.include_router(router)
    for router in webhook_routers():
        app.include_router(router, include_in_schema=False)
    if settings.role == "all":  # local dev: api + worker in one process
        from app.worker.routes import router as worker_router

        app.include_router(worker_router)

    @app.get("/health", include_in_schema=False)
    async def health():
        return {"ok": True, "service": "api", "role": settings.role}

    mcp_server.mount(app)
    holder["bot"] = attach_teams_bot(app)
    return app
