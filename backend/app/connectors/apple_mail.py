"""Apple Mail = the mailboxes behind it (iCloud, Gmail, ...), read over IMAP with an app password.

Apple offers no Mail API. IMAP works for iCloud (imap.mail.me.com) and any other mailbox the user
has in Apple Mail. Polled every minute with a UID cursor (upgrade path: IMAP IDLE worker).
"""

from __future__ import annotations

import asyncio
import ipaddress
import logging
import re
import socket
import ssl
from dataclasses import dataclass
from email.utils import parseaddr
from typing import Any

import httpx

from app.connectors.base import Connector, ConnectResult
from app.core.errors import AppError, ReauthRequired, TransientError
from app.core.models import Actor, ConnectStart, FormField, Kind, Mode
from app.core.signals import Choice, Link, Setup, SignalInfo, Step
from app.core.util import strip_html
from app.core.vault import SecretRecord

log = logging.getLogger(__name__)

DEFAULT_HOST = "imap.mail.me.com"
GMAIL_HOST = "imap.gmail.com"
PORT = 993  # IMAP over TLS, the only way SignalHub talks to a mailbox
ICLOUD_DOMAINS = ("@icloud.com", "@me.com", "@mac.com")
APP_PASSWORD = re.compile(r"[a-z]{4}(-?[a-z]{4}){3}")  # xxxx-xxxx-xxxx-xxxx (Apple), 16 letters (Google)
MAX_FETCH = 25

SETUP = Setup(
    intro="Apple has no sign-in for mail, so SignalHub uses an app password. It can be removed at any time.",
    question="Which mailbox do you use in Apple Mail?",
    choices=[
        Choice(
            id="icloud", label="iCloud", values={"host": DEFAULT_HOST},
            placeholders={"email": "you@icloud.com", "appPassword": "xxxx-xxxx-xxxx-xxxx"},
            step=Step(
                title="Create an app password",
                text="Go to Sign-In and Security, then App-Specific Passwords, and add one called SignalHub. Apple shows it once.",
                link=Link(label="Open Apple Account", url="https://account.apple.com/account/manage"),
            ),
        ),
        Choice(
            id="gmail", label="Gmail", values={"host": GMAIL_HOST},
            placeholders={"email": "you@gmail.com", "appPassword": "xxxx xxxx xxxx xxxx"},
            step=Step(
                title="Create an app password",
                text="Create one called SignalHub. Google offers this only when 2-Step Verification is on for your account.",
                link=Link(label="Open Google app passwords", url="https://myaccount.google.com/apppasswords"),
            ),
        ),
        Choice(
            id="other", label="Other", placeholders={"email": "you@company.com", "appPassword": "App password"},
            step=Step(
                title="Create an app password",
                text="Create an app password in your mail provider’s security settings. Your normal password may not work.",
            ),
        ),
    ],
    fields=[
        FormField(name="email", label="Email address", type="email"),
        FormField(name="appPassword", label="App password", type="password"),
        FormField(name="host", label="IMAP server", placeholder="imap.company.com",
                  help="Your mail provider lists it in its help pages."),
    ],
)


@dataclass
class FetchedMail:
    uid: int
    subject: str
    from_name: str | None
    from_addr: str | None
    date: Any
    text: str
    message_id: str | None


def new_uids(all_uids: list[int], last_uid: int) -> list[int]:
    """IMAP 'n:*' always returns the newest message even when nothing is new -> filter strictly."""
    return sorted(u for u in all_uids if u > last_uid)


def _to_fetched(msg) -> FetchedMail:
    name, addr = None, None
    if getattr(msg, "from_values", None):
        name, addr = msg.from_values.name or None, msg.from_values.email or None
    elif msg.from_:
        name, addr = parseaddr(msg.from_)
    message_id = (msg.headers.get("message-id") or [None])[0]
    return FetchedMail(
        uid=int(msg.uid), subject=msg.subject or "(no subject)", from_name=name, from_addr=addr,
        date=msg.date, text=(msg.text or strip_html(msg.html) or "").strip(),
        message_id=message_id.strip("<> ") if message_id else None,
    )


def _is_public(host: str) -> bool:
    """The address is typed in by the user, so it must never lead into our own network."""
    try:
        found = socket.getaddrinfo(host, PORT, proto=socket.IPPROTO_TCP)
    except (OSError, UnicodeError):
        return False
    return bool(found) and all(ipaddress.ip_address(row[4][0]).is_global for row in found)


def _login_hint(host: str, password: str) -> str:
    if host == DEFAULT_HOST and not APP_PASSWORD.fullmatch(password):
        return "That is not an app-specific password. Create one at account.apple.com (it looks like xxxx-xxxx-xxxx-xxxx)."
    if host == GMAIL_HOST and not APP_PASSWORD.fullmatch(password):
        return "Gmail needs an app password here, not your normal one. Create it at myaccount.google.com/apppasswords (16 letters)."
    return "Login failed - check the email and app password"


def _open(creds: dict[str, Any]):
    """The open inbox. Without a context of our own, the mail library would accept any certificate."""
    from imap_tools import MailBox

    box = MailBox(creds["host"], PORT, timeout=30, ssl_context=httpx.create_ssl_context())
    return box.login(creds["email"], creds["password"], "INBOX")


def _imap_status(creds: dict[str, Any]) -> tuple[int, int, list[FetchedMail]]:
    with _open(creds) as mb:
        st = mb.folder.status("INBOX", ["UIDVALIDITY", "UIDNEXT"])
        latest = [_to_fetched(m) for m in mb.fetch(limit=5, reverse=True, mark_seen=False, bulk=True)]
        return int(st["UIDVALIDITY"]), int(st["UIDNEXT"]), latest


def _imap_fetch_new(creds: dict[str, Any], uid_validity: int, last_uid: int) -> tuple[int, int, list[FetchedMail]]:
    from imap_tools import AND, U

    with _open(creds) as mb:
        st = mb.folder.status("INBOX", ["UIDVALIDITY", "UIDNEXT"])
        validity, uidnext = int(st["UIDVALIDITY"]), int(st["UIDNEXT"])
        if validity != uid_validity:  # mailbox was rebuilt -> restart from "now"
            return validity, uidnext - 1, []
        if uidnext - 1 <= last_uid:
            return validity, last_uid, []
        candidates = [int(u) for u in mb.uids(AND(uid=U(last_uid + 1, "*")))]
        fresh = new_uids(candidates, last_uid)[:MAX_FETCH]  # the oldest first: the next check goes on from there
        if not fresh:
            return validity, last_uid, []
        mails = [_to_fetched(m) for m in mb.fetch(AND(uid=",".join(map(str, fresh))), mark_seen=False, bulk=True)]
        return validity, max(fresh), mails


class AppleMailConnector(Connector):
    info = SignalInfo(
        id="apple_mail", name="Apple Mail", category="email", provider="Apple", mode=Mode.POLL, connect="form",
        description="New email in iCloud, Gmail or another inbox", aliases=("icloud",),
    )

    def setup(self, settings):
        return SETUP

    async def begin_connect(self, ctx, uid, return_to):
        return ConnectResult(ConnectStart(signal=self.info.id, kind="form", message=SETUP.intro, fields=SETUP.fields))

    async def complete_form(self, ctx, uid, payload):
        email = (payload.get("email") or "").strip()
        password = (payload.get("appPassword") or payload.get("password") or "").strip()
        host = (payload.get("host") or DEFAULT_HOST).strip().lower()
        if not email or not password:
            raise AppError(400, "missing_fields", "Email and app password are required")
        if host == DEFAULT_HOST and not email.lower().endswith(ICLOUD_DOMAINS):  # checked before anything is sent to Apple
            raise AppError(400, "not_icloud", "Use your iCloud address here (it ends in @icloud.com, @me.com or @mac.com).")
        if host == GMAIL_HOST:
            password = password.replace(" ", "")  # Google shows it in groups of four
        if not await asyncio.to_thread(_is_public, host):
            raise AppError(400, "bad_host", "That mail server was not found. Check the IMAP server name.")
        creds = {"email": email, "password": password, "host": host}
        try:
            validity, uidnext, _ = await asyncio.to_thread(_imap_status, creds)
        except Exception as e:
            from imap_tools import MailboxLoginError

            if isinstance(e, MailboxLoginError):
                raise AppError(400, "imap_login_failed", _login_hint(host, password)) from e
            log.warning("IMAP connection failed: %s", type(e).__name__)
            if isinstance(e, ssl.SSLError):
                raise AppError(400, "bad_certificate", "That mail server could not prove who it is, so your password was "
                               "not sent. Check the IMAP server name.") from e
            raise AppError(400, "imap_unreachable", "Could not reach that mail server. Check the IMAP server name.") from e
        rec = SecretRecord(uid=uid, signal=self.info.id, credentials=creds,
                           cursor={"uidValidity": validity, "lastUid": uidnext - 1})
        return rec, email

    async def on_connected(self, ctx, conn, rec):
        try:
            validity, uidnext, latest = await asyncio.to_thread(_imap_status, rec.credentials)
        except Exception as e:
            raise TransientError(f"IMAP: {e}") from e
        rec.cursor = {"uidValidity": validity, "lastUid": max(int(rec.cursor.get("lastUid") or 0), uidnext - 1)}
        return [self.to_item(rec.uid, validity, m, backfill=True) for m in latest]

    async def sync(self, ctx, conn, rec):
        try:
            validity, last, mails = await asyncio.to_thread(
                _imap_fetch_new, rec.credentials, int(rec.cursor.get("uidValidity") or 0), int(rec.cursor.get("lastUid") or 0)
            )
        except Exception as e:
            from imap_tools import MailboxLoginError

            if isinstance(e, MailboxLoginError):
                raise ReauthRequired("The mailbox rejected the app password. Create a new one and connect again.") from e
            raise TransientError(f"IMAP: {e}") from e
        rec.cursor = {"uidValidity": validity, "lastUid": last}
        return [self.to_item(rec.uid, validity, m) for m in mails]

    def to_item(self, uid: str, validity: int, m: FetchedMail, backfill: bool = False):
        return self.item(
            uid, kind=Kind.EMAIL, external_id=f"{validity}:{m.uid}",
            title=m.subject, body=m.text, actor=Actor(name=m.from_name, address=m.from_addr),
            occurred_at=m.date if getattr(m.date, "year", 1900) > 1970 else None,
            # message:// opens the mail directly in Apple Mail on Mac / iPhone
            source_url=f"message://%3C{m.message_id}%3E" if m.message_id else None,
            metadata={"imapUid": m.uid}, backfill=backfill,
        )
