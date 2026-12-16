"""The catalog of the 8 signals. Single source of truth for ids, categories and capture modes."""

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel


class SignalId(StrEnum):
    SLACK = "slack"
    TEAMS = "teams"
    OUTLOOK_MAIL = "outlook_mail"
    APPLE_MAIL = "apple_mail"
    SIRI = "siri"
    ANDROID = "android"
    GOOGLE_CALENDAR = "google_calendar"
    OUTLOOK_CALENDAR = "outlook_calendar"


class Category(StrEnum):
    MESSAGING = "messaging"
    EMAIL = "email"
    VOICE = "voice"
    CALENDAR = "calendar"


class Mode(StrEnum):
    PUSH = "push"  # provider calls our webhook (doorbell) -> we sync from a cursor
    POLL = "poll"  # Cloud Scheduler triggers a cursor-based sync every minute
    DEVICE = "device"  # the phone / OS posts captured data to /v1/ingest/device


ConnectKind = Literal["oauth", "form", "device"]


class SignalInfo(BaseModel):
    id: SignalId
    name: str
    category: Category
    provider: str
    default_mode: Mode
    connect_kind: ConnectKind
    description: str


SIGNALS: dict[SignalId, SignalInfo] = {
    s.id: s
    for s in [
        SignalInfo(
            id=SignalId.SLACK, name="Slack", category=Category.MESSAGING, provider="Slack",
            default_mode=Mode.PUSH, connect_kind="oauth",
            description="Messages from channels, private channels and DMs you are in (Slack Events API).",
        ),
        SignalInfo(
            id=SignalId.TEAMS, name="Microsoft Teams", category=Category.MESSAGING, provider="Microsoft",
            default_mode=Mode.POLL, connect_kind="oauth",
            description="Messages from your 1:1, group and meeting chats (Microsoft Graph).",
        ),
        SignalInfo(
            id=SignalId.OUTLOOK_MAIL, name="Outlook Mail", category=Category.EMAIL, provider="Microsoft",
            default_mode=Mode.PUSH, connect_kind="oauth",
            description="New emails in your Outlook inbox (Graph change notifications + delta sync).",
        ),
        SignalInfo(
            id=SignalId.APPLE_MAIL, name="Apple Mail", category=Category.EMAIL, provider="Apple",
            default_mode=Mode.POLL, connect_kind="form",
            description="New emails in your iCloud mailbox (IMAP with an app-specific password).",
        ),
        SignalInfo(
            id=SignalId.SIRI, name="Apple Siri", category=Category.VOICE, provider="Apple",
            default_mode=Mode.DEVICE, connect_kind="device",
            description='Say "Hey Siri, Capture to SignalHub" to record a voice note (Apple Shortcut).',
        ),
        SignalInfo(
            id=SignalId.ANDROID, name="Google Android", category=Category.VOICE, provider="Google",
            default_mode=Mode.DEVICE, connect_kind="device",
            description="Phone calls (call log) and voice notes captured by the SignalHub Android app.",
        ),
        SignalInfo(
            id=SignalId.GOOGLE_CALENDAR, name="Google Calendar", category=Category.CALENDAR, provider="Google",
            default_mode=Mode.PUSH, connect_kind="oauth",
            description="New and changed events in your primary calendar (push channel + sync token).",
        ),
        SignalInfo(
            id=SignalId.OUTLOOK_CALENDAR, name="Outlook Calendar", category=Category.CALENDAR, provider="Microsoft",
            default_mode=Mode.PUSH, connect_kind="oauth",
            description="New and changed events in your Outlook calendar (Graph notifications + delta).",
        ),
    ]
}
