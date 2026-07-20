from __future__ import annotations

import html
import re

from fastapi import Query, Request
from fastapi.responses import HTMLResponse

from app.routes import public_transportation_routes
from app.services.transportation_structured_data_service import (
    build_transportation_structured_data,
)

router = public_transportation_routes.router
_original_transportation_page = public_transportation_routes.transportation_page

_JSON_LD_RE = re.compile(
    r"<script\b(?=[^>]*\btype=[\"']application/ld\+json[\"'])[^>]*>.*?</script>",
    flags=re.IGNORECASE | re.DOTALL,
)
_TITLE_RE = re.compile(r"<title>(.*?)</title>", flags=re.IGNORECASE | re.DOTALL)
_DESCRIPTION_RE = re.compile(
    r"<meta\b(?=[^>]*\bname=[\"']description[\"'])[^>]*\bcontent=[\"']([^\"']*)[\"'][^>]*>",
    flags=re.IGNORECASE,
)
_HERO_RE = re.compile(
    r"<img\b(?=[^>]*\bclass=[\"'][^\"']*object-cover\s+w-full\s+h-full[^\"']*[\"'])[^>]*\bsrc=[\"']([^\"']+)[\"'][^>]*>",
    flags=re.IGNORECASE,
)


def _first_match(pattern: re.Pattern[str], page_html: str, fallback: str) -> str:
    match = pattern.search(page_html)
    if not match:
        return fallback
    return html.unescape(match.group(1)).strip() or fallback


def replace_transportation_json_ld(page_html: str) -> str:
    """Replace only transportation JSON-LD while preserving visual markup."""
    title = _first_match(
        _TITLE_RE,
        page_html,
        "Bali Transportation, Car Rental & Transfer | Bro Dewata",
    )
    description = _first_match(
        _DESCRIPTION_RE,
        page_html,
        (
            "Explore Bro Dewata transportation services in Bali, including "
            "airport transfer, private drop-off, and rental options."
        ),
    )
    hero_image = _first_match(
        _HERO_RE,
        page_html,
        public_transportation_routes.DEFAULT_TRANSPORT_HERO,
    )
    json_ld = build_transportation_structured_data(
        title=title,
        description=description,
        hero_image=hero_image,
    )
    script = (
        '<script id="transportation-json-ld" type="application/ld+json">'
        f"{json_ld}</script>"
    )

    # JSON-LD contains literal \u003c/\u0026 escapes for script safety. A
    # replacement callback prevents re.sub from parsing those as backreferences.
    updated, count = _JSON_LD_RE.subn(lambda _match: script, page_html, count=1)
    if count:
        return updated
    if "</head>" in page_html:
        return page_html.replace("</head>", f"{script}\n</head>", 1)
    return page_html


@router.get("/transportation", response_class=HTMLResponse, tags=["Transportation"])
async def transportation_structured_data_patch(
    request: Request,
    tier: str | None = Query(None),
):
    response = await _original_transportation_page(request, tier)
    body = getattr(response, "body", b"")
    if not body:
        return response

    page_html = body.decode("utf-8") if isinstance(body, (bytes, bytearray)) else str(body)
    updated = replace_transportation_json_ld(page_html)
    response.body = updated.encode("utf-8")
    response.headers["content-length"] = str(len(response.body))
    return response


def _promote_route() -> None:
    wrapper_index = None
    original_index = None
    for index, route in enumerate(router.routes):
        endpoint_name = getattr(getattr(route, "endpoint", None), "__name__", "")
        if endpoint_name == "transportation_structured_data_patch":
            wrapper_index = index
        elif endpoint_name == "transportation_page":
            original_index = index

    if wrapper_index is None or original_index is None:
        return
    wrapper = router.routes.pop(wrapper_index)
    if wrapper_index < original_index:
        original_index -= 1
    router.routes.insert(original_index, wrapper)


_promote_route()
