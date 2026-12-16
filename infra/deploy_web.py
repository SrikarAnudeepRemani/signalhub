#!/usr/bin/env python3
"""Publish mobile/dist to Firebase Hosting with the gcloud login (no firebase-tools login needed).

Usage:  cd mobile && npx expo export -p web && cd .. && PROJECT_ID=my-project uv run --project backend python infra/deploy_web.py
Headers, rewrites and cleanUrls are read from firebase.json, so both deploy paths behave the same.
"""
import gzip
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
PROJECT = os.environ.get("PROJECT_ID") or sys.exit("Set PROJECT_ID")
SITE = os.environ.get("SITE", PROJECT)
API = "https://firebasehosting.googleapis.com/v1beta1"
TOKEN = subprocess.run(["gcloud", "auth", "print-access-token"], capture_output=True, text=True, check=True).stdout.strip()
client = httpx.Client(timeout=120, headers={"Authorization": f"Bearer {TOKEN}", "x-goog-user-project": PROJECT})


def call(method: str, url: str, body=None, raw: bytes | None = None) -> dict:
    kind = "application/octet-stream" if raw is not None else "application/json"
    r = client.request(method, url, content=raw if raw is not None else (json.dumps(body) if body is not None else None),
                       headers={"Content-Type": kind})
    if r.status_code >= 400:
        sys.exit(f"{method} {url.split('?')[0]} -> {r.status_code}: {r.text[:600]}")
    return r.json() if r.text.strip().startswith("{") else {}


hosting = json.loads((ROOT / "firebase.json").read_text())["hosting"]
dist = ROOT / hosting["public"]
if not (dist / "index.html").exists():
    sys.exit(f"{dist}/index.html not found - run: cd mobile && npx expo export -p web")

config = {
    "cleanUrls": hosting.get("cleanUrls", False),
    "rewrites": [{"glob": r["source"], "path": r["destination"]} for r in hosting.get("rewrites", [])],
    "headers": [{"glob": h["source"], "headers": {x["key"]: x["value"] for x in h["headers"]}} for h in hosting.get("headers", [])],
}
files, blobs = {}, {}
for f in sorted(p for p in dist.rglob("*") if p.is_file()):
    rel = f.relative_to(dist)
    if any(part.startswith(".") for part in rel.parts):
        continue
    gz = gzip.compress(f.read_bytes(), 9, mtime=0)
    digest = hashlib.sha256(gz).hexdigest()
    files["/" + rel.as_posix()] = digest
    blobs[digest] = gz

apk = ROOT / "mobile" / "release" / "signalhub.apk"  # from infra/android-build.yaml; git-ignored
if apk.exists():
    gz = gzip.compress(apk.read_bytes(), 1, mtime=0)
    digest = hashlib.sha256(gz).hexdigest()
    files["/download/signalhub.apk"], blobs[digest] = digest, gz

version = call("POST", f"{API}/sites/{SITE}/versions", {"config": config})["name"]
need = call("POST", f"{API}/{version}:populateFiles", {"files": files})
for digest in need.get("uploadRequiredHashes", []):
    call("POST", f"{need['uploadUrl']}/{digest}", raw=blobs[digest])
call("PATCH", f"{API}/{version}?updateMask=status", {"status": "FINALIZED"})
call("POST", f"{API}/sites/{SITE}/releases?versionName={version}", {})
print(f"✅ {len(files)} files live at https://{SITE}.web.app")
