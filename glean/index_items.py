"""Push a user's SignalHub items into Glean as a custom datasource (Glean Indexing API).

Every document is permissioned to its owner only (allowedUsers = [owner email]), so Glean Search and
Glean Assistant show it to that person alone.

Usage (with the backend venv):
  uv run --project backend python glean/index_items.py --dry-run            # print Glean documents
  GLEAN_INSTANCE=acme GLEAN_INDEXING_TOKEN=... \
  uv run --project backend python glean/index_items.py --setup              # create the datasource once
  uv run --project backend python glean/index_items.py                      # index the latest items

Env: SIGNALHUB_API (API base URL), SIGNALHUB_PAT (personal API token from Settings),
     OWNER_EMAIL (the Glean user's email), GLEAN_INSTANCE, GLEAN_INDEXING_TOKEN.
"""

from __future__ import annotations

import argparse
import json
import os
from datetime import datetime
from pathlib import Path

import httpx

DATASOURCE = "signalhub"


def to_glean_document(item: dict, owner_email: str) -> dict:
    """SignalHub CapturedItem -> Glean DocumentDefinition."""
    occurred = int(datetime.fromisoformat(item["occurredAt"].replace("Z", "+00:00")).timestamp())
    actor = item.get("actor") or {}
    return {
        "datasource": DATASOURCE,
        "objectType": item["kind"],
        "id": item["id"],
        "title": item["title"],
        "body": {"mimeType": "text/plain", "textContent": item.get("body") or ""},
        "viewURL": item.get("sourceUrl") or f"{os.environ.get('SIGNALHUB_WEB', 'https://signalhub.web.app')}/feed",
        "author": {"email": actor["address"]} if "@" in (actor.get("address") or "") else {"name": actor.get("name") or "unknown"},
        "createdAt": occurred,
        "updatedAt": occurred,
        "tags": [item["signal"], item["category"]],
        "permissions": {"allowedUsers": [{"email": owner_email}], "allowAnonymousAccess": False},
    }


def fetch_items(api: str, pat: str, limit: int) -> list[dict]:
    resp = httpx.get(f"{api}/v1/items", params={"limit": limit}, headers={"Authorization": f"Bearer {pat}"}, timeout=30)
    resp.raise_for_status()
    return resp.json()["items"]


def glean(path: str, body: dict) -> None:
    base = f"https://{os.environ['GLEAN_INSTANCE']}-be.glean.com/api/index/v1"
    resp = httpx.post(f"{base}/{path}", json=body, headers={"Authorization": f"Bearer {os.environ['GLEAN_INDEXING_TOKEN']}"}, timeout=60)
    print(path, resp.status_code, resp.text[:200])
    resp.raise_for_status()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--setup", action="store_true", help="create/update the custom datasource")
    ap.add_argument("--dry-run", action="store_true", help="print documents instead of calling Glean")
    ap.add_argument("--limit", type=int, default=100)
    args = ap.parse_args()

    if args.setup:
        glean("adddatasource", json.loads((Path(__file__).parent / "datasource.json").read_text()))
        return
    items = fetch_items(os.environ["SIGNALHUB_API"].rstrip("/"), os.environ["SIGNALHUB_PAT"], args.limit)
    docs = [to_glean_document(i, os.environ["OWNER_EMAIL"]) for i in items]
    if args.dry_run:
        print(json.dumps(docs[:3], indent=2))
        print(f"... {len(docs)} documents ready for datasource '{DATASOURCE}'")
        return
    for start in range(0, len(docs), 50):
        glean("indexdocuments", {"datasource": DATASOURCE, "documents": docs[start : start + 50]})


if __name__ == "__main__":
    main()
