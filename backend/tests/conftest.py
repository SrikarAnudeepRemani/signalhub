import os

os.environ.update(
    {
        "LOCAL_MODE": "1",
        "ROLE": "all",
        "API_BASE_URL": "https://api.test",
        "WEB_BASE_URL": "https://web.test",
        "STATE_SIGNING_KEY": "test-state-signing-key-not-a-real-secret",
        "SLACK_CLIENT_ID": "slack-client",
        "SLACK_CLIENT_SECRET": "slack-secret",
        "SLACK_SIGNING_SECRET": "slack-signing-secret",
        "MS_CLIENT_ID": "ms-client",
        "MS_CLIENT_SECRET": "ms-secret",
        "GOOGLE_OAUTH_CLIENT_ID": "g-client",
        "GOOGLE_OAUTH_CLIENT_SECRET": "g-secret",
        "MAX_USERS": "3",
        "TEAMS_BOT_CLIENT_ID": "",
        "TEAMS_BOT_CLIENT_SECRET": "",
    }
)

import httpx  # noqa: E402
import pytest  # noqa: E402
import respx  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.context import build_ctx, set_ctx  # noqa: E402

get_settings.cache_clear()


@pytest.fixture
def mock_http():
    with respx.mock(assert_all_called=False) as router:
        yield router


@pytest.fixture
async def ctx(mock_http):
    context = build_ctx(get_settings(), http=httpx.AsyncClient())
    context.bus.raise_errors = True
    set_ctx(context)
    yield context
    await context.http.aclose()
    set_ctx(None)


@pytest.fixture
async def client(ctx):
    from app.api.main import create_api_app

    app = create_api_app()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="https://api.test") as c:
        yield c


def auth(uid: str = "u1") -> dict[str, str]:
    return {"Authorization": f"Bearer dev:{uid}"}
