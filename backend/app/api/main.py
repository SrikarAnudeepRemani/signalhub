"""Public API service: REST + OAuth callbacks + webhooks + device ingest + Teams bot + MCP server."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import mcp_server
from app.api.routes import account, ingest, oauth, signals, webhooks
from app.api.teams_bot import attach_teams_bot
from app.core.config import get_settings
from app.core.context import close_ctx, init_ctx
from app.core.errors import AppError
from app.core.logging import setup_logging

DESCRIPTION = (
    "SignalHub captures 8 enterprise & personal signals (Slack, Teams, Outlook Mail, Apple Mail, Siri, "
    "Android, Google Calendar, Outlook Calendar) in near real time into one store."
)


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
        teams = holder.get("teams")
        if teams is not None:
            await teams.initialize()  # registers POST /api/messages (Bot Framework JWT validation built in)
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
    for router in (account.router, signals.router, ingest.router, oauth.router, webhooks.router):
        app.include_router(router)
    if settings.role == "all":  # local dev: api + worker in one process
        from app.worker.routes import router as worker_router

        app.include_router(worker_router)

    @app.get("/health", include_in_schema=False)
    async def health():
        return {"ok": True, "service": "api", "role": settings.role}

    mcp_server.mount(app)
    holder["teams"] = attach_teams_bot(app)
    return app
