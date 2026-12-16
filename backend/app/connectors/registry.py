"""Signal -> connector registry. Adding a 9th signal = one new Connector class + one line here."""

from __future__ import annotations

from app.connectors.apple_mail import AppleMailConnector
from app.connectors.base import Connector
from app.connectors.device import AndroidConnector, SiriConnector
from app.connectors.google_calendar import GoogleCalendarConnector
from app.connectors.outlook import OutlookCalendarConnector, OutlookMailConnector
from app.connectors.slack import SlackConnector
from app.connectors.teams_chat import TeamsChatConnector
from app.core.errors import AppError
from app.core.signals import SignalId

CONNECTORS: dict[SignalId, Connector] = {
    c.signal: c
    for c in (
        SlackConnector(),
        TeamsChatConnector(),
        OutlookMailConnector(),
        AppleMailConnector(),
        SiriConnector(),
        AndroidConnector(),
        GoogleCalendarConnector(),
        OutlookCalendarConnector(),
    )
}


def get_connector(signal: SignalId | str) -> Connector:
    try:
        return CONNECTORS[SignalId(signal)]
    except (ValueError, KeyError) as e:
        raise AppError(404, "unknown_signal", f"Unknown signal: {signal}") from e
