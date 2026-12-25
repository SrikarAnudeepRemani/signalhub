# In simple words: Tells the app which signals exist, with their names, groups and connect steps. So a new
# signal shows up without changing the app's screens.

"""What the apps need to know about the signals: names, groups, connect pages and limits. Nothing about a user.

The app starts with a copy of this, so that its first page does not wait for the server. To refresh the copy:
  uv run python -m app.core.services.catalog > ../mobile/src/lib/catalog.json
"""

from __future__ import annotations

import json
from typing import Any
from urllib.parse import urlsplit

from app.connectors.oauth import OAuthConnector
from app.connectors.registry import CONNECTORS
from app.core.config import Settings
from app.core.signals import CATEGORIES


def catalog(settings: Settings) -> dict[str, Any]:
    setups = {signal: c.setup(settings) for signal, c in CONNECTORS.items()}
    sign_in = {urlsplit(c.provider.authorize_url).netloc for c in CONNECTORS.values() if isinstance(c, OAuthConnector)}
    return {
        "signals": [
            {**c.info.to_doc(), "setup": setups[signal].to_doc() if setups[signal] else None}
            for signal, c in CONNECTORS.items()
        ],
        "categories": [c.to_doc() for c in CATEGORIES.values()],
        "signInPages": sorted(f"https://{host}/" for host in sign_in),  # the only pages a sign-in window may open
        "webBaseUrl": settings.web_base_url.rstrip("/"),
        "retentionDays": settings.item_retention_days,
        "maxUsers": settings.max_users,
    }


def bundled() -> str:
    """The copy inside the app: default settings, so it is the same on every computer."""
    return json.dumps(catalog(Settings.model_construct()), indent=2, ensure_ascii=False) + "\n"


if __name__ == "__main__":
    print(bundled(), end="")
