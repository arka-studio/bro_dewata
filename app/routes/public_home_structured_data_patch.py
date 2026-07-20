from __future__ import annotations

import html
import re

from fastapi import Request
from fastapi.responses import HTMLResponse

from app.routes import admin_packages, public_home_fast_patch, public_home_mobile_search_patch
from app.services.public_structured_data_service import build_homepage_structured_data

router = admin_packages.router

_JSON_LD_RE = re.compile(
    r"<script\b(?=[^>]*\btype=[\"']application/ld\+json[\"'])[^>]*>.*?</script>",
    flags=re.IGNORECASE | re.DOTALL,
)
_OG_IMAGE_RE = re.compile(
    r"<meta\b(?=[^>]*\bproperty=[\"']og:image[\"'])[^>]*\bcontent=[\"']([^\"']+)[\"'][^>]*>",
    flags=re.IGNORECASE,
)


def _hero_image_from_html(page_html: str) -> str | None:
    match = _OG_IMAGE_RE.search(page_html)
    return html.unescape(match.group(1)).strip() if match else None


def replace_homepage_json_ld(page_html: str) -> str:
    """Replace only the homepage JSON-LD script; preserve all visual markup."""
    json_ld = build_homepage_structured_data(
        title=public_home_fast_patch.HOME_TITLE,
        description=public_home_fast_patch.HOME_DESCRIPTION,
        hero_image=_hero_image_from_html(page_html),
    )
    script = (
        '<script id="homepage-json-ld" type="application/ld+json">'
        f"{json_ld}</script>"
    )

    # A replacement string is parsed by re.sub and treats sequences such as
    # \u003c or \u0026 as replacement escapes. JSON-LD deliberately contains
    # those sequences for script safety, so return the script from a function
    # to insert it literally.
    updated, count = _JSON_LD_RE.subn(lambda _match: script, page_html, count=1)
    if count:
        return updated
    if "</head>" in page_html:
        return page_html.replace("</head>", f"{script}\n</head>", 1)
    return page_html


@router.get("/", response_class=HTMLResponse, tags=["Pages"])
async def homepage_structured_data_patch(request: Request):
    response = await public_home_mobile_search_patch.home_mobile_search_patch(request)
    body = getattr(response, "body", b"")
    if not body:
        return response

    page_html = body.decode("utf-8") if isinstance(body, (bytes, bytearray)) else str(body)
    updated = replace_homepage_json_ld(page_html)
    response.body = updated.encode("utf-8")
    response.headers["content-length"] = str(len(response.body))
    return response


# Keep this wrapper in front of every previously registered homepage handler.
if router.routes:
    router.routes.insert(0, router.routes.pop())
