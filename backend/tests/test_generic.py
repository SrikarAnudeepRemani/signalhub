"""Keeps the code generic: one signal list, no signal named in shared code, and settings that really work."""

import json
import re
from datetime import timedelta
from pathlib import Path

import pytest

from app.api import teams_bot
from app.connectors.calendars import when
from app.connectors.registry import SIGNALS, get_connector
from app.core import config
from app.core.models import Kind, Mode
from app.core.services import catalog, pipeline
from app.core.signals import CATEGORIES
from app.core.util import utcnow
from tests.conftest import auth
from tests.helpers import items_for

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "mobile" / "src"


def test_the_app_starts_with_the_current_catalog():
    assert (APP / "lib" / "catalog.json").read_text() == catalog.bundled(), (
        "The app's copy is out of date. Run in backend/: "
        "uv run python -m app.core.services.catalog > ../mobile/src/lib/catalog.json"
    )


def test_every_signal_is_complete():
    for signal, info in SIGNALS.items():
        assert info.category in CATEGORIES
        assert (ROOT / "mobile" / "assets" / "logos" / f"{signal}.png").exists(), f"no logo for {signal}"
        assert info.connect == "oauth" or get_connector(signal).setup(config.Settings()), f"no connect page for {signal}"


def test_shared_code_names_no_signal():
    """A signal's id in quotes means a special case. Those belong in its connector."""
    named = re.compile(rf"""["'`]({'|'.join(SIGNALS)})["'`]""")
    shared = [p for p in (ROOT / "backend" / "app").rglob("*.py") if p.parent.name != "connectors"]
    shared += [p for p in APP.rglob("*.ts*")]
    found = [
        f"{path.relative_to(ROOT)}:{n}: {line.strip()}"
        for path in shared
        for n, line in enumerate(path.read_text().splitlines(), 1)
        if named.search(line) and "Platform." not in line  # 'android' is also the name of a platform
    ]
    assert found == []


def test_no_deployment_address_in_the_code():
    hosted = re.compile(r"https://[\w.-]+\.(web\.app|firebaseapp\.com|run\.app)")
    files = [*(ROOT / "backend" / "app").rglob("*.py"), *APP.rglob("*.ts*"), *(ROOT / "mobile" / "public").glob("*.html")]
    files += [p for folder in ("infra", "teams", "glean", "scripts") for p in (ROOT / folder).iterdir()
              if p.suffix in (".py", ".sh", ".json", ".yaml")]
    assert [str(p.relative_to(ROOT)) for p in files if hosted.search(p.read_text())] == []


def test_teams_app_offers_the_commands_of_the_bot():
    manifest = json.loads((ROOT / "teams" / "manifest.template.json").read_text())
    offered = {c["title"] for c in manifest["bots"][0]["commandLists"][0]["commands"]}
    assert offered == {*re.findall(r"^- `(\w+)", teams_bot.HELP, re.M), "help"}


def test_static_pages_show_the_catalog():
    """infra/deploy_web.py fills these in with the live values. The text in the files is what the default settings give."""
    current = catalog.catalog(config.Settings.model_construct())
    expected = {
        "signals": ", ".join(s["name"] for s in current["signals"]),
        "retentionDays": str(current["retentionDays"]), "maxUsers": str(current["maxUsers"]),
    }
    pages = "".join((ROOT / "mobile" / "public" / f"{name}.html").read_text() for name in ("privacy", "terms"))
    assert dict(re.findall(r'data-catalog="(\w+)">([^<]*)<', pages)) == expected


def test_env_example_lists_only_real_settings():
    """The deploy scripts read the names from this file."""
    names = re.findall(r"^([A-Z][A-Z0-9_]*)=", (ROOT / "backend" / ".env.example").read_text(), re.M)
    assert names and {n.lower() for n in names} <= set(config.Settings.model_fields)


async def test_retention_follows_the_setting(ctx, client, monkeypatch):
    monkeypatch.setattr(ctx.settings, "item_retention_days", 7)
    item = get_connector("slack").item("u1", kind=Kind.MESSAGE, external_id="1", title="hi", occurred_at=utcnow())
    await pipeline.save_items(ctx, "u1", [item])
    assert (await items_for("u1"))[0]["expireAt"] == item.captured_at + timedelta(days=7)
    assert (await client.get("/v1/catalog")).json()["retentionDays"] == 7


async def test_only_device_signals_take_items_from_a_device(client):
    r = await client.post("/v1/ingest/device", json={"signal": "slack", "text": "hi"}, headers=auth())
    assert r.status_code == 400 and r.json()["error"]["code"] == "not_a_device_signal"
    assert {s for s, i in SIGNALS.items() if i.mode == Mode.DEVICE} == {"siri", "android"}


def test_cloud_run_needs_a_real_signing_key(monkeypatch):
    monkeypatch.setenv("K_SERVICE", "signalhub-api")
    config.get_settings.cache_clear()
    config.get_settings()  # the test key is not the default one
    monkeypatch.delenv("STATE_SIGNING_KEY")
    monkeypatch.setattr(config, "Settings", type("S", (config.Settings,), {"model_config": {"env_file": None}}))
    config.get_settings.cache_clear()
    with pytest.raises(RuntimeError, match="STATE_SIGNING_KEY"):
        config.get_settings()
    monkeypatch.undo()
    config.get_settings.cache_clear()


@pytest.mark.parametrize(("start", "end", "text"), [
    ("2026-12-16T15:00:00.000Z", "2026-12-16T16:00:00.000Z", "Wed 16 Dec 15:00 UTC → Wed 16 Dec 16:00 UTC"),
    ("2026-12-25", "2026-12-26", "Fri 25 Dec, all day"),
    ("2026-12-25", "2026-12-28", "Fri 25 Dec → Sun 27 Dec, all day"),
])
def test_event_times_as_text(start, end, text):
    assert when(start, end) == text
