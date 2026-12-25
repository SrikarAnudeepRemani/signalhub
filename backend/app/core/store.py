# In simple words: The only file that reads and writes the database. It uses Firestore in the cloud, and memory
# for tests and local work. The rest of the code does not need to know which one it is.

"""Persistence port + adapters: Firestore (production) and in-memory (tests / offline dev).

Firestore layout (see docs/database.md):
  users/{uid}                          profile + settings            (client: owner read)
  users/{uid}/connections/{signal}     live status of each signal    (client: owner read)
  users/{uid}/items/{itemId}           captured items (TTL expireAt) (client: owner read)
  secrets/{uid}_{signal}               KMS ciphertext + cursors      (server only)
  routes/{key}                         webhook/token -> user lookup  (server only)
  teams_refs/{uid}                     Teams conversation for bot    (server only)
  audit/{autoId}                       connect/disconnect trail      (server only)
  meta/stats                           userCount (100-user cap)      (server only)
"""

from __future__ import annotations

import asyncio
import copy
from datetime import datetime
from typing import Any, Protocol


class Store(Protocol):
    # users
    async def get_user(self, uid: str) -> dict | None: ...
    async def put_user(self, uid: str, data: dict) -> None: ...
    async def find_user_by_email(self, email: str) -> dict | None: ...
    async def delete_user(self, uid: str) -> None: ...
    async def reserve_user_slot(self, max_users: int) -> bool: ...
    async def release_user_slot(self) -> None: ...

    # connections (status board)
    async def get_connection(self, uid: str, signal: str) -> dict | None: ...
    async def put_connection(self, uid: str, signal: str, data: dict) -> None: ...
    async def list_connections(self, uid: str) -> list[dict]: ...
    async def due_poll_connections(self, now: datetime) -> list[dict]: ...
    async def expiring_connections(self, before: datetime) -> list[dict]: ...

    # secrets (server-only)
    async def get_secret(self, uid: str, signal: str) -> dict | None: ...
    async def put_secret(self, uid: str, signal: str, data: dict) -> None: ...
    async def update_secret(self, uid: str, signal: str, fields: dict) -> None: ...
    async def delete_secret(self, uid: str, signal: str) -> None: ...

    # routes (webhook ids / tokens -> user)
    async def get_route(self, key: str) -> dict | None: ...
    async def put_route(self, key: str, data: dict) -> None: ...
    async def delete_route(self, key: str) -> None: ...
    async def find_routes(self, uid: str, *, signal: str | None = None, type_: str | None = None) -> list[tuple[str, dict]]: ...
    async def routes_with_prefix(self, prefix: str) -> list[tuple[str, dict]]: ...

    # items
    async def save_item(self, uid: str, item_id: str, doc: dict, *, mutable: bool) -> bool: ...
    async def list_items(
        self, uid: str, *, signal: str | None = None, limit: int = 50,
        before: datetime | None = None, since: datetime | None = None,
    ) -> list[dict]: ...
    async def delete_items(self, uid: str, *, signal: str | None = None) -> int: ...

    # misc
    async def add_audit(self, entry: dict) -> None: ...
    async def put_teams_ref(self, uid: str, data: dict) -> None: ...
    async def get_teams_ref(self, uid: str) -> dict | None: ...


# --------------------------------------------------------------------------------------------
# In-memory adapter
# --------------------------------------------------------------------------------------------
class MemoryStore:
    def __init__(self) -> None:
        self.users: dict[str, dict] = {}
        self.connections: dict[tuple[str, str], dict] = {}
        self.secrets: dict[tuple[str, str], dict] = {}
        self.routes: dict[str, dict] = {}
        self.items: dict[str, dict[str, dict]] = {}
        self.audit: list[dict] = []
        self.teams_refs: dict[str, dict] = {}
        self.user_count = 0
        self._lock = asyncio.Lock()

    async def get_user(self, uid):
        return copy.deepcopy(self.users.get(uid))

    async def put_user(self, uid, data):
        self.users.setdefault(uid, {}).update(copy.deepcopy(data))

    async def find_user_by_email(self, email):
        for u in self.users.values():
            if u.get("email") == email:
                return copy.deepcopy(u)
        return None

    async def delete_user(self, uid):
        self.users.pop(uid, None)
        self.items.pop(uid, None)
        for key in [k for k in self.connections if k[0] == uid]:
            self.connections.pop(key, None)
        self.teams_refs.pop(uid, None)

    async def reserve_user_slot(self, max_users):
        async with self._lock:
            if self.user_count >= max_users:
                return False
            self.user_count += 1
            return True

    async def release_user_slot(self):
        async with self._lock:
            self.user_count = max(0, self.user_count - 1)

    async def get_connection(self, uid, signal):
        return copy.deepcopy(self.connections.get((uid, signal)))

    async def put_connection(self, uid, signal, data):
        self.connections.setdefault((uid, signal), {}).update(copy.deepcopy(data))

    async def list_connections(self, uid):
        return [copy.deepcopy(v) for (u, _), v in self.connections.items() if u == uid]

    async def due_poll_connections(self, now):
        return [
            copy.deepcopy(c)
            for c in self.connections.values()
            if c.get("mode") == "poll" and c.get("status") == "connected" and c.get("nextPollAt") and c["nextPollAt"] <= now
        ]

    async def expiring_connections(self, before):
        return [
            copy.deepcopy(c)
            for c in self.connections.values()
            if c.get("status") == "connected" and c.get("subscriptionExpiresAt") and c["subscriptionExpiresAt"] <= before
        ]

    async def get_secret(self, uid, signal):
        return copy.deepcopy(self.secrets.get((uid, signal)))

    async def put_secret(self, uid, signal, data):
        self.secrets[(uid, signal)] = copy.deepcopy(data)

    async def update_secret(self, uid, signal, fields):
        if (uid, signal) in self.secrets:
            self.secrets[(uid, signal)].update(copy.deepcopy(fields))

    async def delete_secret(self, uid, signal):
        self.secrets.pop((uid, signal), None)

    async def get_route(self, key):
        return copy.deepcopy(self.routes.get(key))

    async def put_route(self, key, data):
        self.routes[key] = copy.deepcopy(data)

    async def delete_route(self, key):
        self.routes.pop(key, None)

    async def find_routes(self, uid, *, signal=None, type_=None):
        out = []
        for k, v in self.routes.items():
            if v.get("uid") != uid:
                continue
            if signal is not None and v.get("signal") != signal:
                continue
            if type_ is not None and v.get("type") != type_:
                continue
            out.append((k, copy.deepcopy(v)))
        return out

    async def routes_with_prefix(self, prefix):
        return [(k, copy.deepcopy(v)) for k, v in self.routes.items() if k.startswith(prefix)]

    async def save_item(self, uid, item_id, doc, *, mutable):
        bucket = self.items.setdefault(uid, {})
        if item_id in bucket:
            if mutable:
                bucket[item_id].update(copy.deepcopy(doc))
            return False
        bucket[item_id] = copy.deepcopy(doc)
        return True

    async def list_items(self, uid, *, signal=None, limit=50, before=None, since=None):
        rows = [{**doc, "id": item_id} for item_id, doc in self.items.get(uid, {}).items()]
        if signal:
            rows = [r for r in rows if r.get("signal") == signal]
        if before:
            rows = [r for r in rows if r["occurredAt"] < before]
        if since:
            rows = [r for r in rows if r["occurredAt"] >= since]
        rows.sort(key=lambda r: r["occurredAt"], reverse=True)
        return copy.deepcopy(rows[:limit])

    async def delete_items(self, uid, *, signal=None):
        bucket = self.items.get(uid, {})
        doomed = [k for k, v in bucket.items() if signal is None or v.get("signal") == signal]
        for k in doomed:
            bucket.pop(k, None)
        return len(doomed)

    async def add_audit(self, entry):
        self.audit.append(copy.deepcopy(entry))

    async def put_teams_ref(self, uid, data):
        self.teams_refs[uid] = copy.deepcopy(data)

    async def get_teams_ref(self, uid):
        return copy.deepcopy(self.teams_refs.get(uid))


# --------------------------------------------------------------------------------------------
# Firestore adapter
# --------------------------------------------------------------------------------------------
class FirestoreStore:
    def __init__(self, project: str | None = None) -> None:
        from google.cloud import firestore

        self._fs = firestore
        self.db = firestore.AsyncClient(project=project or None)

    # -- helpers --
    def _user(self, uid):
        return self.db.collection("users").document(uid)

    def _conn(self, uid, signal):
        return self._user(uid).collection("connections").document(signal)

    def _items(self, uid):
        return self._user(uid).collection("items")

    def _secret(self, uid, signal):
        return self.db.collection("secrets").document(f"{uid}_{signal}")

    @staticmethod
    def _f(field, op, value):
        from google.cloud.firestore_v1.base_query import FieldFilter

        return FieldFilter(field, op, value)

    # -- users --
    async def get_user(self, uid):
        snap = await self._user(uid).get()
        return snap.to_dict() if snap.exists else None

    async def put_user(self, uid, data):
        await self._user(uid).set(data, merge=True)

    async def find_user_by_email(self, email):
        q = self.db.collection("users").where(filter=self._f("email", "==", email)).limit(1)
        async for snap in q.stream():
            return snap.to_dict()
        return None

    async def delete_user(self, uid):
        await self.delete_items(uid)
        async for snap in self._user(uid).collection("connections").stream():
            await snap.reference.delete()
        await self.db.collection("teams_refs").document(uid).delete()
        await self._user(uid).delete()

    async def reserve_user_slot(self, max_users):
        ref = self.db.collection("meta").document("stats")
        transaction = self.db.transaction()

        @self._fs.async_transactional
        async def _reserve(tx):
            snap = await ref.get(transaction=tx)
            count = (snap.to_dict() or {}).get("userCount", 0) if snap.exists else 0
            if count >= max_users:
                return False
            tx.set(ref, {"userCount": count + 1}, merge=True)
            return True

        return await _reserve(transaction)

    async def release_user_slot(self):
        await self.db.collection("meta").document("stats").set({"userCount": self._fs.Increment(-1)}, merge=True)

    # -- connections --
    async def get_connection(self, uid, signal):
        snap = await self._conn(uid, signal).get()
        return snap.to_dict() if snap.exists else None

    async def put_connection(self, uid, signal, data):
        await self._conn(uid, signal).set(data, merge=True)

    async def list_connections(self, uid):
        return [s.to_dict() async for s in self._user(uid).collection("connections").stream()]

    async def due_poll_connections(self, now):
        q = (
            self.db.collection_group("connections")
            .where(filter=self._f("mode", "==", "poll"))
            .where(filter=self._f("status", "==", "connected"))
            .where(filter=self._f("nextPollAt", "<=", now))
            .limit(500)
        )
        return [s.to_dict() async for s in q.stream()]

    async def expiring_connections(self, before):
        q = (
            self.db.collection_group("connections")
            .where(filter=self._f("status", "==", "connected"))
            .where(filter=self._f("subscriptionExpiresAt", "<=", before))
            .limit(500)
        )
        return [s.to_dict() async for s in q.stream()]

    # -- secrets --
    async def get_secret(self, uid, signal):
        snap = await self._secret(uid, signal).get()
        return snap.to_dict() if snap.exists else None

    async def put_secret(self, uid, signal, data):
        await self._secret(uid, signal).set(data)

    async def update_secret(self, uid, signal, fields):
        await self._secret(uid, signal).update(fields)  # replaces whole map fields (cursor/subscription)

    async def delete_secret(self, uid, signal):
        await self._secret(uid, signal).delete()

    # -- routes --
    async def get_route(self, key):
        snap = await self.db.collection("routes").document(key).get()
        return snap.to_dict() if snap.exists else None

    async def put_route(self, key, data):
        await self.db.collection("routes").document(key).set(data)

    async def delete_route(self, key):
        await self.db.collection("routes").document(key).delete()

    async def find_routes(self, uid, *, signal=None, type_=None):
        q = self.db.collection("routes").where(filter=self._f("uid", "==", uid))
        if signal is not None:
            q = q.where(filter=self._f("signal", "==", signal))
        if type_ is not None:
            q = q.where(filter=self._f("type", "==", type_))
        return [(s.id, s.to_dict()) async for s in q.stream()]

    async def routes_with_prefix(self, prefix):
        routes = self.db.collection("routes")
        q = routes.where(filter=self._f("__name__", ">=", routes.document(prefix)))
        q = q.where(filter=self._f("__name__", "<", routes.document(prefix + "\uf8ff")))  # sorts after every key we use
        return [(s.id, s.to_dict()) async for s in q.stream()]

    # -- items --
    async def save_item(self, uid, item_id, doc, *, mutable):
        from google.api_core.exceptions import AlreadyExists

        ref = self._items(uid).document(item_id)
        try:
            await ref.create(doc)
            return True
        except AlreadyExists:
            if mutable:
                await ref.set(doc, merge=True)
            return False

    async def list_items(self, uid, *, signal=None, limit=50, before=None, since=None):
        q = self._items(uid)
        if signal:
            q = q.where(filter=self._f("signal", "==", signal))
        if before:
            q = q.where(filter=self._f("occurredAt", "<", before))
        if since:
            q = q.where(filter=self._f("occurredAt", ">=", since))
        q = q.order_by("occurredAt", direction=self._fs.Query.DESCENDING).limit(limit)
        return [{**s.to_dict(), "id": s.id} async for s in q.stream()]

    async def delete_items(self, uid, *, signal=None):
        deleted = 0
        while True:
            q = self._items(uid)
            if signal:
                q = q.where(filter=self._f("signal", "==", signal))
            snaps = [s async for s in q.limit(300).stream()]
            if not snaps:
                return deleted
            batch = self.db.batch()
            for s in snaps:
                batch.delete(s.reference)
            await batch.commit()
            deleted += len(snaps)

    # -- misc --
    async def add_audit(self, entry):
        await self.db.collection("audit").add(entry)

    async def put_teams_ref(self, uid, data):
        await self.db.collection("teams_refs").document(uid).set(data)

    async def get_teams_ref(self, uid):
        snap = await self.db.collection("teams_refs").document(uid).get()
        return snap.to_dict() if snap.exists else None


def strip_none(data: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in data.items() if v is not None}
