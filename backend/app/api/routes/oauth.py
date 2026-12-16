"""OAuth redirect target for Slack / Microsoft / Google."""

from __future__ import annotations

import html
import logging
from urllib.parse import urlencode

from fastapi import APIRouter
from fastapi.responses import HTMLResponse, RedirectResponse

from app.core.context import get_ctx
from app.core.errors import AppError
from app.core.services import connections
from app.core.signals import SIGNALS, SignalId

router = APIRouter(tags=["oauth"])
log = logging.getLogger(__name__)
_SAFE_SCHEMES = ("signalhub://", "exp://", "exps://")


def _safe_return(url: str | None) -> str | None:
    if not url:
        return None
    s = get_ctx().settings
    allowed = (*_SAFE_SCHEMES, s.web_base_url.rstrip("/") + "/", "http://localhost:")
    return url if url.startswith(allowed) else None


def _page(title: str, message: str, ok: bool) -> HTMLResponse:
    color = "#16a34a" if ok else "#dc2626"
    body = f"""<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1">
<title>SignalHub</title><style>body{{font-family:-apple-system,Segoe UI,Roboto,sans-serif;display:flex;min-height:90vh;
align-items:center;justify-content:center;background:#0b1020;color:#e5e7eb}}.c{{max-width:420px;padding:32px;
border-radius:16px;background:#141a2e;text-align:center}}h1{{color:{color};font-size:22px}}p{{color:#9ca3af}}</style>
</head><body><div class="c"><h1>{html.escape(title)}</h1><p>{html.escape(message)}</p>
<p>You can close this window and return to SignalHub.</p></div>
<script>setTimeout(function(){{try{{window.close()}}catch(e){{}}}},1500)</script></body></html>"""
    return HTMLResponse(body, status_code=200 if ok else 400)


@router.get("/oauth/callback/{provider}")
async def oauth_callback(provider: str, code: str | None = None, state: str | None = None, error: str | None = None):
    if error or not code or not state:
        st = await connections.fail_oauth(state, error or "missing code")
        target = _safe_return(st.get("returnTo") if st else None)
        if target:
            return RedirectResponse(f"{target}{'&' if '?' in target else '?'}{urlencode({'status': 'cancelled'})}")
        return _page("Connection cancelled", error or "The provider did not return an authorization code.", ok=False)
    try:
        st = await connections.complete_oauth(code, state)
    except AppError as e:
        return _page("Connection failed", e.message, ok=False)
    except Exception:
        log.exception("oauth callback failed")
        return _page("Connection failed", "Unexpected error - please try again.", ok=False)
    name = SIGNALS[SignalId(st["signal"])].name
    target = _safe_return(st.get("returnTo"))
    if target:
        query = urlencode({"status": "connected", "signal": st["signal"]})
        return RedirectResponse(f"{target}{'&' if '?' in target else '?'}{query}")
    return _page(f"{name} connected ✓", "Capture has started. New items will appear in your feed within seconds.", ok=True)
