# In simple words: Describes what a signal is: its name, its group, how it connects and the steps the app shows.
# The signals themselves are in the connectors folder.

"""What a signal is. The signals themselves are declared by their connectors; see connectors/registry.py."""

from typing import Literal

from pydantic import Field

from app.core.models import FormField, Mode, Model


class Category(Model):
    """A group of signals. Colours are the app's business (mobile/src/theme.tsx)."""

    id: str
    label: str
    short: str  # for narrow columns
    icon: str  # a name from mobile/src/components/icons.ts
    emoji: str  # for chat messages
    one: str  # "1 message"
    many: str  # "2 messages"


CATEGORIES: dict[str, Category] = {
    c.id: c
    for c in (
        Category(id="messaging", label="Messages", short="Msgs", icon="message-square", emoji="💬",
                 one="message", many="messages"),
        Category(id="email", label="Email", short="Email", icon="mail", emoji="✉️", one="email", many="emails"),
        Category(id="voice", label="Calls and notes", short="Calls", icon="mic", emoji="🎙️",
                 one="call or note", many="calls and notes"),
        Category(id="calendar", label="Calendar", short="Cal.", icon="calendar", emoji="📅",
                 one="calendar update", many="calendar updates"),
    )
}


class SignalInfo(Model):
    id: str  # part of item ids and database paths, so it never changes
    name: str
    category: str
    provider: str
    mode: Mode  # how new items normally arrive
    connect: Literal["oauth", "form", "device"]  # sign-in window, form, or a key for a device
    description: str
    aliases: tuple[str, ...] = ()  # other names people use with the bot and with assistants
    platform: str | None = None  # set when only the SignalHub app on that kind of phone can connect it
    creates: Literal["event"] | None = None  # what people can add to it from SignalHub


# ---- the connect page of signals that need more than a sign-in window ------------------------------
class Link(Model):
    label: str
    url: str | None = None  # None = not set up on this server


class Step(Model):
    title: str
    text: str = ""
    link: Link | None = None
    quote: str | None = None  # words to say or type


class Choice(Model):
    """One answer to `Setup.question`, e.g. the kind of mailbox."""

    id: str
    label: str
    step: Step
    values: dict[str, str] = Field(default_factory=dict)  # form fields this choice already answers
    placeholders: dict[str, str] = Field(default_factory=dict)


class Setup(Model):
    intro: str
    question: str | None = None
    choices: list[Choice] = Field(default_factory=list)
    steps: list[Step] = Field(default_factory=list)
    fields: list[FormField] = Field(default_factory=list)
    elsewhere: str | None = None  # shown on devices that cannot connect this signal
