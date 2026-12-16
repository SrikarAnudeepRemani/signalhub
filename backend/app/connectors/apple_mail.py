"""Apple Mail = the iCloud mailbox behind it, read over IMAP with an app-specific password.

Apple offers no Mail API. IMAP works for iCloud (imap.mail.me.com) and any other mailbox the user
has in Apple Mail. Polled every minute with a UID cursor (upgrade path: IMAP IDLE worker).
"""

from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass
from email.utils import parseaddr
from typing import Any

from app.connectors.base import Connector, ConnectResult
from app.core.errors import AppError, ReauthRequired, TransientError
from app.core.models import Actor, ConnectStart, FormField, Kind, make_item
from app.core.signals import SignalId
from app.core.util import strip_html
from app.core.vault import SecretRecord

log = logging.getLogger(__name__)

DEFAULT_HOST = "imap.mail.me.com"
DEFAULT_PORT = 993
ICLOUD_DOMAINS = ("@icloud.com", "@me.com", "@mac.com")
APP_PASSWORD = re.compile(r"[a-z]{4}(-?[a-z]{4}){3}")  # xxxx-xxxx-xxxx-xxxx
MAX_FETCH = 25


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


def _imap_status(creds: dict[str, Any]) -> tuple[int, int, list[FetchedMail]]:
    from imap_tools import MailBox

    with MailBox(creds["host"], int(creds["port"]), timeout=30).login(creds["email"], creds["password"], "INBOX") as mb:
        st = mb.folder.status("INBOX", ["UIDVALIDITY", "UIDNEXT"])
        latest = [_to_fetched(m) for m in mb.fetch(limit=5, reverse=True, mark_seen=False, bulk=True)]
        return int(st["UIDVALIDITY"]), int(st["UIDNEXT"]), latest


def _imap_fetch_new(creds: dict[str, Any], uid_validity: int, last_uid: int) -> tuple[int, int, list[FetchedMail]]:
    from imap_tools import AND, MailBox, U

    with MailBox(creds["host"], int(creds["port"]), timeout=30).login(creds["email"], creds["password"], "INBOX") as mb:
        st = mb.folder.status("INBOX", ["UIDVALIDITY", "UIDNEXT"])
        validity, uidnext = int(st["UIDVALIDITY"]), int(st["UIDNEXT"])
        if validity != uid_validity:  # mailbox was rebuilt -> restart from "now"
            return validity, uidnext - 1, []
        if uidnext - 1 <= last_uid:
            return validity, last_uid, []
        candidates = [int(u) for u in mb.uids(AND(uid=U(last_uid + 1, "*")))]
        fresh = new_uids(candidates, last_uid)[-MAX_FETCH:]
        if not fresh:
            return validity, last_uid, []
        mails = [_to_fetched(m) for m in mb.fetch(AND(uid=",".join(map(str, fresh))), mark_seen=False, bulk=True)]
        return validity, max(fresh), mails


class AppleMailConnector(Connector):
    signal = SignalId.APPLE_MAIL

    async def begin_connect(self, ctx, uid, return_to):
        return ConnectResult(
            ConnectStart(
                signal=self.signal, kind="form",
                message="Apple has no Mail API, so SignalHub reads your iCloud inbox over IMAP using an "
                "app-specific password (never your Apple ID password).",
                fields=[
                    FormField(name="email", label="iCloud email", type="email", placeholder="you@icloud.com"),
                    FormField(
                        name="appPassword", label="App-specific password", type="password",
                        placeholder="xxxx-xxxx-xxxx-xxxx",
                        help="account.apple.com → Sign-In and Security → App-Specific Passwords → +",
                    ),
                    FormField(name="host", label="IMAP server", required=False, default=DEFAULT_HOST,
                              help="Leave as is for iCloud. Any IMAP mailbox in Apple Mail works."),
                ],
            )
        )

    async def complete_form(self, ctx, uid, payload):
        email = (payload.get("email") or "").strip()
        password = (payload.get("appPassword") or payload.get("password") or "").strip()
        if not email or not password:
            raise AppError(400, "missing_fields", "Email and app-specific password are required")
        creds = {
            "email": email, "password": password,
            "host": (payload.get("host") or DEFAULT_HOST).strip(), "port": int(payload.get("port") or DEFAULT_PORT),
        }
        icloud = creds["host"] == DEFAULT_HOST
        if icloud and not email.lower().endswith(ICLOUD_DOMAINS):  # checked before anything is sent to Apple
            raise AppError(400, "not_icloud", "Use your iCloud address here (it ends in @icloud.com, @me.com or @mac.com).")
        try:
            validity, uidnext, _ = await asyncio.to_thread(_imap_status, creds)
        except Exception as e:
            from imap_tools import MailboxLoginError

            if isinstance(e, MailboxLoginError):
                hint = "Login failed - check the email and app-specific password"
                if icloud and not APP_PASSWORD.fullmatch(password):
                    hint = ("That is not an app-specific password. Create one at account.apple.com "
                            "(it looks like xxxx-xxxx-xxxx-xxxx).")
                raise AppError(400, "imap_login_failed", hint) from e
            raise AppError(400, "imap_unreachable", f"Could not reach the IMAP server: {e}") from e
        rec = SecretRecord(uid=uid, signal=self.signal.value, credentials=creds,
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
                raise ReauthRequired("iCloud rejected the app-specific password") from e
            raise TransientError(f"IMAP: {e}") from e
        rec.cursor = {"uidValidity": validity, "lastUid": last}
        return [self.to_item(rec.uid, validity, m) for m in mails]

    def to_item(self, uid: str, validity: int, m: FetchedMail, backfill: bool = False):
        return make_item(
            user_id=uid, signal=self.signal, kind=Kind.EMAIL, external_id=f"{validity}:{m.uid}",
            title=m.subject, body=m.text, actor=Actor(name=m.from_name, address=m.from_addr),
            occurred_at=m.date if getattr(m.date, "year", 1900) > 1970 else None,
            # message:// opens the mail directly in Apple Mail on Mac / iPhone
            source_url=f"message://%3C{m.message_id}%3E" if m.message_id else None,
            metadata={"imapUid": m.uid}, backfill=backfill,
        )
