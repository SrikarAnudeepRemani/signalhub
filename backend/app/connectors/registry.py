# In simple words: The list of all nine signals. The app, the Teams bot and the AI tools all read this one list.
# To add a signal, we write its connector and add it here.

"""Every signal SignalHub knows. The server, the app, the Teams bot and the MCP server all read this list.

To add a signal: write its connector, add it to the list below, and put its logo in mobile/assets/logos.
See docs/adding-a-signal.md.
"""

from __future__ import annotations

from fastapi import APIRouter

from app.connectors.apple_mail import AppleMailConnector
from app.connectors.base import Connector
from app.connectors.device import AndroidConnector, SiriConnector
from app.connectors.gmail import GmailConnector
from app.connectors.google_calendar import GoogleCalendarConnector
from app.connectors.outlook import OutlookCalendarConnector, OutlookMailConnector
from app.connectors.slack import SlackConnector
from app.connectors.teams_chat import TeamsChatConnector
from app.core.errors import AppError
from app.core.signals import SignalInfo

CONNECTORS: dict[str, Connector] = {}
SIGNALS: dict[str, SignalInfo] = {}


def register(connector: Connector) -> None:
    CONNECTORS[connector.info.id] = connector
    SIGNALS[connector.info.id] = connector.info


for _connector in (
    SlackConnector(),
    TeamsChatConnector(),
    OutlookMailConnector(),
    GmailConnector(),
    AppleMailConnector(),
    SiriConnector(),
    AndroidConnector(),
    GoogleCalendarConnector(),
    OutlookCalendarConnector(),
):
    register(_connector)


def get_connector(signal: str) -> Connector:
    if signal not in CONNECTORS:
        raise AppError(404, "unknown_signal", f"Unknown signal: {signal}")
    return CONNECTORS[signal]


def signal_name(signal: str) -> str:
    return SIGNALS[signal].name if signal in SIGNALS else signal


def names() -> str:
    """All signals in one sentence, for texts shown to people and to AI assistants."""
    found = [s.name for s in SIGNALS.values()]
    return f"{', '.join(found[:-1])} and {found[-1]}"


def webhook_routers() -> list[APIRouter]:
    """One per provider: several signals can share the same addresses."""
    return list({id(c.webhooks): c.webhooks for c in CONNECTORS.values() if c.webhooks}.values())
