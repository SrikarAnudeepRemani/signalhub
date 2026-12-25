# In simple words: The start file of the server. We build one image and run it as two services. The ROLE setting
# decides which one starts: api (public) or worker (private).

"""ASGI entrypoint. One image, two Cloud Run services: ROLE=api (public) or ROLE=worker (private)."""

from app.core.config import get_settings

if get_settings().role == "worker":
    from app.worker.main import create_worker_app

    app = create_worker_app()
else:
    from app.api.main import create_api_app

    app = create_api_app()
