# In simple words: The page where Google, Microsoft or Slack sends the user back after sign-in. It finishes the
# connection and takes the user back to the app.

"""Where every provider sends the user back to after the sign-in window."""

from __future__ import annotations

import html
import logging
from urllib.parse import urlencode

from fastapi import APIRouter
from fastapi.responses import HTMLResponse, RedirectResponse

from app.connectors.registry import signal_name
from app.core.context import get_ctx
from app.core.errors import AppError
from app.core.services import connections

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
    """For people who came from a link (Teams bot, assistants), and for errors. Its style is the website's page.css."""
    web = html.escape(get_ctx().settings.web_base_url.rstrip("/"))
    close = "<script>setTimeout(function(){try{window.close()}catch(e){}},1500)</script>" if ok else ""
    body = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>SignalHub</title>
<link rel="stylesheet" href="{web}/page.css"></head><body class="result {'good' if ok else 'bad'}">
<img src="{web}/icon-192.png" width="56" height="56" alt=""><h1>{html.escape(title)}</h1><p>{html.escape(message)}</p>
<p>You can close this window, or <a href="{web}/">open SignalHub</a>.</p>{close}</body></html>"""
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
    target = _safe_return(st.get("returnTo"))
    if target:
        query = urlencode({"status": "connected", "signal": st["signal"]})
        return RedirectResponse(f"{target}{'&' if '?' in target else '?'}{query}")
    return _page(f"{signal_name(st['signal'])} connected", "Capture has started. New items will appear in your feed within seconds.", ok=True)
