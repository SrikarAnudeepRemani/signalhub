"""ASGI entrypoint. One image, two Cloud Run services: ROLE=api (public) or ROLE=worker (private)."""

from app.core.config import get_settings

if get_settings().role == "worker":
    from app.worker.main import create_worker_app

    app = create_worker_app()
else:
    from app.api.main import create_api_app

    app = create_api_app()
