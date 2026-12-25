# In simple words: Saves and loads each user's tokens, always encrypted. It also keeps our position (the
# cursor), so we know where to continue reading.

"""SecretVault: per-connection credentials (encrypted) + sync state (cursor / subscription).

Only the `credentials` dict is encrypted (KMS). Cursors and subscription ids are not secret but
still live in the server-only `secrets` collection so clients never see them.
"""

from __future__ import annotations

import base64
import hashlib
import json
import time
from dataclasses import dataclass, field
from typing import Any

from app.core.crypto import Crypto
from app.core.store import Store
from app.core.util import utcnow

_CACHE_TTL_SECONDS = 300


@dataclass
class SecretRecord:
    uid: str
    signal: str
    credentials: dict[str, Any] = field(default_factory=dict)
    cursor: dict[str, Any] = field(default_factory=dict)
    subscription: dict[str, Any] = field(default_factory=dict)


class SecretVault:
    def __init__(self, store: Store, crypto: Crypto) -> None:
        self.store = store
        self.crypto = crypto
        self._cache: dict[str, tuple[float, dict[str, Any]]] = {}

    async def load(self, uid: str, signal: str) -> SecretRecord | None:
        doc = await self.store.get_secret(uid, signal)
        if not doc:
            return None
        ciphertext = base64.b64decode(doc["ciphertext"])
        key = hashlib.sha256(ciphertext).hexdigest()
        cached = self._cache.get(key)
        if cached and cached[0] > time.monotonic():
            creds = dict(cached[1])
        else:
            creds = json.loads(await self.crypto.decrypt(ciphertext))
            self._cache[key] = (time.monotonic() + _CACHE_TTL_SECONDS, dict(creds))
        return SecretRecord(uid, signal, creds, dict(doc.get("cursor") or {}), dict(doc.get("subscription") or {}))

    async def save(self, rec: SecretRecord) -> None:
        """Full save (re-encrypts credentials). Use after connect."""
        ciphertext = await self.crypto.encrypt(json.dumps(rec.credentials).encode())
        await self.store.put_secret(
            rec.uid,
            rec.signal,
            {
                "ciphertext": base64.b64encode(ciphertext).decode(),
                "cursor": rec.cursor,
                "subscription": rec.subscription,
                "updatedAt": utcnow(),
            },
        )

    async def save_credentials(self, rec: SecretRecord) -> None:
        """After a token refresh. Leaves cursor and subscription alone: another process may have moved them on."""
        ciphertext = await self.crypto.encrypt(json.dumps(rec.credentials).encode())
        await self.store.update_secret(
            rec.uid, rec.signal, {"ciphertext": base64.b64encode(ciphertext).decode(), "updatedAt": utcnow()}
        )

    async def save_state(self, rec: SecretRecord) -> None:
        """Cheap save of cursor + subscription only (no KMS call)."""
        await self.store.update_secret(
            rec.uid, rec.signal, {"cursor": rec.cursor, "subscription": rec.subscription, "updatedAt": utcnow()}
        )

    async def delete(self, uid: str, signal: str) -> None:
        await self.store.delete_secret(uid, signal)
