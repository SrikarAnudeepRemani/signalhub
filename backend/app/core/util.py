# In simple words: Small helpers that many files use: time, hashes, and cleaning or shortening text.

"""Small pure helpers (time, hashing, text cleanup)."""

import hashlib
import html
import json
import re
import secrets
from datetime import UTC, datetime

_FRACTION = re.compile(r"^(.*\.\d{6})\d+(.*)$")
_HIDDEN = re.compile(r"(?is)<(style|script|head)\b.*?</\1\s*>")  # not text for people
_TAG = re.compile(r"<[^>]+>")
_WS = re.compile(r"[ \t\r\f\v]+")
_NL = re.compile(r"\n{3,}")


def utcnow() -> datetime:
    return datetime.now(UTC)


def ensure_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def parse_iso(value: str | None) -> datetime | None:
    """Parse ISO-8601 strings from Graph/Google ('Z', 7-digit fractions, naive = UTC)."""
    if not value:
        return None
    s = value.strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    m = _FRACTION.match(s)
    if m:
        s = m.group(1) + m.group(2)
    try:
        return ensure_utc(datetime.fromisoformat(s))
    except ValueError:
        return None


def to_iso(dt: datetime) -> str:
    return ensure_utc(dt).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def sha1_hex(value: str) -> str:
    return hashlib.sha1(value.encode()).hexdigest()  # noqa: S324 - used for ids, not security


def same_secret(a: str | None, b: str | None) -> bool:
    """Compare two secrets without revealing, by timing, how much of them matched."""
    return bool(a) and bool(b) and secrets.compare_digest(a, b)


def strip_html(value: str | None) -> str:
    if not value:
        return ""
    text = re.sub(r"(?i)<br\s*/?>|</p>|</div>", "\n", _HIDDEN.sub("", value))
    text = html.unescape(_TAG.sub("", text))
    text = _WS.sub(" ", text)
    return _NL.sub("\n\n", text).strip()


def truncate(value: str | None, limit: int = 2000) -> str:
    if not value:
        return ""
    value = value.strip()
    return value if len(value) <= limit else value[: limit - 1].rstrip() + "…"


def provider_error(status: int, text: str) -> str:
    """Short, readable reason from a provider error body (Graph and Google both use {"error": {"message"}})."""
    try:
        err = json.loads(text).get("error")
        message = err.get("message") if isinstance(err, dict) else err
    except (ValueError, AttributeError):
        message = None
    return str(message or text or f"HTTP {status}").strip()[:300]
