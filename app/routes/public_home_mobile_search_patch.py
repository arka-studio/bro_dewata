from __future__ import annotations

from urllib.parse import quote

from fastapi import Request
from fastapi.responses import HTMLResponse

from app.core.config import settings
from app.routes import admin_packages, public_home_autocomplete_patch

router = admin_packages.router

MOBILE_SEARCH_STYLE_MARKER = "home-mobile-search-balance"
MOBILE_SEARCH_STYLE = f"""
<style id=\"{MOBILE_SEARCH_STYLE_MARKER}\">
  @media (max-width: 640px) {{
    .search-shell {{
      width: 100%;
    }}

    .search-shell .search-box {{
      height: 58px !important;
      min-height: 58px !important;
      flex-wrap: nowrap !important;
      border-radius: 999px !important;
      padding: 0 !important;
    }}

    .search-shell .search-box span {{
      flex: 0 0 auto;
      margin-left: 18px !important;
    }}

    .search-shell .search-box input[name=\"q\"] {{
      min-width: 0;
      flex: 1 1 auto;
      padding: 0 18px 0 12px;
    }}

    .search-shell .search-box button {{
      display: none !important;
    }}

    .search-shell .autocomplete-panel {{
      top: calc(100% + 10px);
      max-height: 330px;
    }}
  }}
</style>
"""


def _whatsapp_number() -> str:
    return settings.BRO_DEWATA_WHATSAPP_NUMBER.strip().replace("+", "").replace(" ", "")


def _home_whatsapp_url() -> str:
    message = "Hi Bro Dewata! I want to plan a Bali day."
    return f"https://wa.me/{_whatsapp_number()}?text={quote(message)}"


def _inject_mobile_search_style(html: str) -> str:
    if MOBILE_SEARCH_STYLE_MARKER in html:
        return html

    if "</head>" in html:
        return html.replace("</head>", f"{MOBILE_SEARCH_STYLE}\n</head>", 1)

    return html


def _inject_home_whatsapp_url(html: str) -> str:
    whatsapp_url = _home_whatsapp_url()
    return html.replace(
        'href="https://wa.me/"',
        f'href="{whatsapp_url}" target="_blank" rel="noopener"',
    )


@router.get("/", response_class=HTMLResponse, tags=["Pages"])
async def home_mobile_search_patch(request: Request):
    response = await public_home_autocomplete_patch.home_autocomplete_patch(request)
    body = getattr(response, "body", b"")
    if not body:
        return response

    html = body.decode("utf-8") if isinstance(body, (bytes, bytearray)) else str(body)
    html = _inject_mobile_search_style(html)
    html = _inject_home_whatsapp_url(html)
    return HTMLResponse(content=html, status_code=response.status_code)


# Keep this homepage patch in front of the previously registered / handlers.
if router.routes:
    router.routes.insert(0, router.routes.pop())
