from __future__ import annotations

from fastapi import Request
from fastapi.responses import HTMLResponse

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


def _inject_mobile_search_style(html: str) -> str:
    if MOBILE_SEARCH_STYLE_MARKER in html:
        return html

    if "</head>" in html:
        return html.replace("</head>", f"{MOBILE_SEARCH_STYLE}\n</head>", 1)

    return html


@router.get("/", response_class=HTMLResponse, tags=["Pages"])
async def home_mobile_search_patch(request: Request):
    response = await public_home_autocomplete_patch.home_autocomplete_patch(request)
    body = getattr(response, "body", b"")
    if not body:
        return response

    html = body.decode("utf-8") if isinstance(body, (bytes, bytearray)) else str(body)
    html = _inject_mobile_search_style(html)
    return HTMLResponse(content=html, status_code=response.status_code)


# Keep this homepage patch in front of the previously registered / handlers.
if router.routes:
    router.routes.insert(0, router.routes.pop())
