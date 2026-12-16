#!/usr/bin/env python3
"""Generate and sign the "Capture to SignalHub" Apple Shortcut (macOS only: uses the `shortcuts` CLI).

The file holds NO token: Shortcuts asks each user to paste their own when they add it.
Usage:  API_BASE_URL=https://... python3 infra/make_siri_shortcut.py   ->  mobile/public/Capture to SignalHub.shortcut
"""
import os
import plistlib
import subprocess
import sys
import tempfile
from pathlib import Path

API = (os.environ.get("API_BASE_URL") or sys.exit("Set API_BASE_URL")).rstrip("/")
OUT = Path(__file__).resolve().parent.parent / "mobile" / "public" / "Capture to SignalHub.shortcut"
TOKEN_ID, SPOKEN_ID = "6E1B5C0A-7F0B-4C55-9B0E-5A1D2F3C4B01", "6E1B5C0A-7F0B-4C55-9B0E-5A1D2F3C4B02"


def text(value: str, var: tuple[str, str] | None = None) -> dict:
    """Plain text, optionally followed by the output of an earlier action (uuid, name)."""
    v: dict = {"string": value}
    if var:
        v = {"string": value + "￼", "attachmentsByRange": {
            f"{{{len(value)}, 1}}": {"Type": "ActionOutput", "OutputUUID": var[0], "OutputName": var[1]}}}
    return {"Value": v, "WFSerializationType": "WFTextTokenString"}


def fields(items: dict[str, dict]) -> dict:
    rows = [{"WFItemType": 0, "WFKey": text(k), "WFValue": v} for k, v in items.items()]
    return {"Value": {"WFDictionaryFieldValueItems": rows}, "WFSerializationType": "WFDictionaryFieldValue"}


def action(name: str, **params) -> dict:
    return {"WFWorkflowActionIdentifier": f"is.workflow.actions.{name}", "WFWorkflowActionParameters": params}


workflow = {
    "WFWorkflowActions": [
        action("gettext", UUID=TOKEN_ID, WFTextActionText=""),
        action("dictatetext", UUID=SPOKEN_ID, WFDictateTextStopListening="After Pause"),
        action("downloadurl", WFURL=f"{API}/v1/ingest/device", WFHTTPMethod="POST", ShowHeaders=True,
               WFHTTPHeaders=fields({"Authorization": text("Bearer ", (TOKEN_ID, "Text"))}),
               WFHTTPBodyType="JSON",
               WFJSONValues=fields({"signal": text("siri"), "kind": text("voice_note"),
                                    "text": text("", (SPOKEN_ID, "Dictated Text")), "device": text("Siri")})),
        action("speaktext", WFText="Captured"),
    ],
    "WFWorkflowImportQuestions": [{
        "ActionIndex": 0, "Category": "Parameter", "ParameterKey": "WFTextActionText", "DefaultValue": "",
        "Text": "Paste your SignalHub Siri token (Signals > Apple Siri > Connect)"}],
    "WFWorkflowIcon": {"WFWorkflowIconStartColor": 3679049983, "WFWorkflowIconGlyphNumber": 59771},
    "WFWorkflowClientVersion": "2700.0.4", "WFWorkflowMinimumClientVersion": 900, "WFWorkflowMinimumClientVersionString": "900",
    "WFWorkflowInputContentItemClasses": [], "WFWorkflowOutputContentItemClasses": [], "WFWorkflowTypes": [],
    "WFWorkflowHasOutputFallback": False, "WFWorkflowHasShortcutInputVariables": False,
}
with tempfile.TemporaryDirectory() as tmp:
    raw = Path(tmp) / "unsigned.shortcut"
    raw.write_bytes(plistlib.dumps(workflow, fmt=plistlib.FMT_BINARY))
    subprocess.run(["shortcuts", "sign", "--mode", "anyone", "--input", str(raw), "--output", str(OUT)], check=True)
print(f"✅ {OUT} ({OUT.stat().st_size} bytes)")
