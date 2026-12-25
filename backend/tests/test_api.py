"""API-level tests: auth, registration cap, status board, device signals (Siri / Android), tokens."""

from tests.conftest import auth
from tests.helpers import items_for


async def test_health(client):
    r = await client.get("/health")
    assert r.status_code == 200 and r.json()["ok"] is True


async def test_unauthenticated_is_rejected(client):
    r = await client.get("/v1/signals")
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "unauthorized"


async def test_register_duplicate_and_user_cap(client):
    body = {"email": "a@example.com", "password": "password123", "displayName": "A"}
    assert (await client.post("/v1/auth/register", json=body)).status_code == 201
    dup = await client.post("/v1/auth/register", json=body)
    assert dup.status_code == 409
    for i in (2, 3):
        r = await client.post("/v1/auth/register", json={**body, "email": f"u{i}@example.com"})
        assert r.status_code == 201
    over = await client.post("/v1/auth/register", json={**body, "email": "u4@example.com"})
    assert over.status_code == 403 and over.json()["error"]["code"] == "user_cap"  # MAX_USERS=3 in tests


async def test_status_board_lists_every_signal(client):
    r = await client.get("/v1/signals", headers=auth())
    signals = r.json()["signals"]
    assert [s["signal"] for s in signals] == [
        "slack", "teams", "outlook_mail", "gmail", "apple_mail", "siri", "android", "google_calendar", "outlook_calendar"
    ]
    assert all(s["status"] == "disconnected" for s in signals)


async def test_siri_shortcut_end_to_end(client):
    r = await client.post("/v1/connections/siri/connect", headers=auth(), json={})
    assert r.status_code == 200
    start = r.json()
    assert start["kind"] == "device"
    token = start["device"]["token"]
    assert token.startswith("shp_dev_")

    board = {s["signal"]: s for s in (await client.get("/v1/signals", headers=auth())).json()["signals"]}
    assert board["siri"]["status"] == "connected"

    note = {"signal": "siri", "kind": "voice_note", "text": "Call Priya about the Q3 launch", "clientId": "n-1"}
    hdr = {"Authorization": f"Bearer {token}"}
    assert (await client.post("/v1/ingest/device", json=note, headers=hdr)).status_code == 202
    assert (await client.post("/v1/ingest/device", json=note, headers=hdr)).status_code == 202  # duplicate
    rows = await items_for("u1", "siri")
    assert len(rows) == 1 and rows[0]["kind"] == "voice_note" and rows[0]["latencyMs"] is not None

    feed = (await client.get("/v1/items", headers=auth())).json()["items"]
    assert feed[0]["title"].startswith("Call Priya")

    # device tokens cannot read data, and cannot post to another signal
    assert (await client.get("/v1/items", headers=hdr)).status_code == 403
    wrong = await client.post("/v1/ingest/device", json={**note, "signal": "android"}, headers=hdr)
    assert wrong.status_code == 403

    # disconnect revokes the token
    d = await client.delete("/v1/connections/siri?purge=true", headers=auth())
    assert d.json()["deletedItems"] == 1
    again = await client.post("/v1/ingest/device", json=note, headers=hdr)
    assert again.status_code == 401


async def test_search_results_carry_their_own_id(client):
    """The feed keys its rows by id: without one, every result looked selected and old results stayed on screen."""
    token = (await client.post("/v1/connections/siri/connect", headers=auth(), json={})).json()["device"]["token"]
    hdr = {"Authorization": f"Bearer {token}"}
    for n, text in enumerate(("Northwind contract", "Northwind invoice", "Buy milk")):
        note = {"signal": "siri", "kind": "voice_note", "text": text, "clientId": f"n-{n}"}
        assert (await client.post("/v1/ingest/device", json=note, headers=hdr)).status_code == 202

    found = (await client.get("/v1/items/search", params={"q": "northwind"}, headers=auth())).json()["items"]
    assert {i["title"] for i in found} == {"Northwind contract", "Northwind invoice"}
    assert len({i["id"] for i in found}) == 2 and all(i["id"].startswith("siri_") for i in found)
    assert (await client.get("/v1/items/search", params={"q": "zzzz"}, headers=auth())).json()["items"] == []


async def test_android_call_capture(client):
    token = (await client.post("/v1/connections/android/connect", headers=auth("u2"), json={})).json()["device"]["token"]
    call = {"signal": "android", "kind": "call", "clientId": "c-1",
            "call": {"number": "+15550100", "name": "Mom", "direction": "missed", "durationSeconds": 0}}
    r = await client.post("/v1/ingest/device", json=call, headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 202
    rows = await items_for("u2", "android")
    assert rows[0]["title"] == "Missed call from Mom" and rows[0]["kind"] == "call"


async def test_ingest_requires_connection(client):
    r = await client.post("/v1/ingest/device", json={"signal": "siri", "text": "hi"}, headers=auth("u3"))
    assert r.status_code == 409


async def test_personal_api_tokens(client):
    created = (await client.post("/v1/tokens", headers=auth(), json={"label": "Claude"})).json()
    pat = created["token"]
    assert pat.startswith("shp_pat_")
    # a PAT can read data (used by MCP clients) but cannot mint new tokens
    assert (await client.get("/v1/signals", headers={"Authorization": f"Bearer {pat}"})).status_code == 200
    assert (await client.post("/v1/tokens", headers={"Authorization": f"Bearer {pat}"}, json={})).status_code == 403
    listed = (await client.get("/v1/tokens", headers=auth())).json()["tokens"]
    assert listed[0]["id"] == created["id"]
    assert (await client.delete(f"/v1/tokens/{created['id']}", headers=auth())).status_code == 200
    assert (await client.get("/v1/signals", headers={"Authorization": f"Bearer {pat}"})).status_code == 401


async def test_unknown_signal(client):
    r = await client.post("/v1/connections/myspace/connect", headers=auth(), json={})
    assert r.status_code == 404
