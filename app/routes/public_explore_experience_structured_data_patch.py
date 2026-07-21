from __future__ import annotations

import html
import re
from typing import Any

from fastapi import Request
from fastapi.responses import HTMLResponse

from app.routes import public_explore_experience
from app.services.explore_experience_structured_data_service import (
    build_explore_experience_structured_data,
)

router = public_explore_experience.router
_original_explore_experience = public_explore_experience.explore_experience

_JSON_LD_RE = re.compile(
    r"<script\b(?=[^>]*\btype=[\"']application/ld\+json[\"'])[^>]*>.*?</script>",
    flags=re.IGNORECASE | re.DOTALL,
)
_TITLE_RE = re.compile(r"<title>(.*?)</title>", flags=re.IGNORECASE | re.DOTALL)
_DESCRIPTION_RE = re.compile(
    r"<meta\b(?=[^>]*\bname=[\"']description[\"'])[^>]*\bcontent=[\"']([^\"']*)[\"'][^>]*>",
    flags=re.IGNORECASE,
)
_OG_IMAGE_RE = re.compile(
    r"<meta\b(?=[^>]*\bproperty=[\"']og:image[\"'])[^>]*\bcontent=[\"']([^\"']*)[\"'][^>]*>",
    flags=re.IGNORECASE,
)

_DEFAULT_TITLE = "Bali Travel Experiences & Destinations - Bro Dewata"
_DEFAULT_DESCRIPTION = (
    "Explore curated Bali travel experiences, attractions, and destinations selected "
    "from published places with rating 4+ and at least 50 reviews."
)


def _first_match(pattern: re.Pattern[str], page_html: str, fallback: str = "") -> str:
    match = pattern.search(page_html)
    if not match:
        return fallback
    return html.unescape(match.group(1)).strip() or fallback


def replace_explore_experience_json_ld(
    page_html: str,
    *,
    categories: list[dict[str, Any]] | None = None,
) -> str:
    """Replace only the existing JSON-LD script and preserve all visual markup."""
    title = _first_match(_TITLE_RE, page_html, _DEFAULT_TITLE)
    description = _first_match(_DESCRIPTION_RE, page_html, _DEFAULT_DESCRIPTION)
    og_image = _first_match(_OG_IMAGE_RE, page_html)
    primary_image = og_image or next(
        (str(item.get("image") or "").strip() for item in categories or [] if item.get("image")),
        "",
    )

    json_ld = build_explore_experience_structured_data(
        title=title,
        description=description,
        categories=categories or [],
        primary_image=primary_image,
    )
    script = (
        '<script id="explore-experience-json-ld" type="application/ld+json">'
        f"{json_ld}</script>"
    )

    # JSON-LD contains literal \u003c/\u0026 escapes for script safety. A callback
    # prevents re.sub from interpreting those values as replacement escapes.
    updated, count = _JSON_LD_RE.subn(lambda _match: script, page_html, count=1)
    if count:
        return updated
    if "</head>" in page_html:
        return page_html.replace("</head>", f"{script}\n</head>", 1)
    return page_html


@router.get("/explore-experience", response_class=HTMLResponse, tags=["Pages"])
async def explore_experience_structured_data_patch(request: Request):
    response = await _original_explore_experience(request)
    body = getattr(response, "body", b"")
    if not body:
        return response

    categories: list[dict[str, Any]] = []
    try:
        categories, _scanned_count, _cache_hit = (
            await public_explore_experience._explore_experience_all_category_cards()
        )
    except Exception:
        # The page remains available with a valid core graph if category loading fails.
        categories = []

    page_html = body.decode("utf-8") if isinstance(body, (bytes, bytearray)) else str(body)
    updated = replace_explore_experience_json_ld(page_html, categories=categories)
    response.body = updated.encode("utf-8")
    response.headers["content-length"] = str(len(response.body))
    return response


def _promote_route() -> None:
    wrapper_index = None
    original_index = None
    for index, route in enumerate(router.routes):
        endpoint_name = getattr(getattr(route, "endpoint", None), "__name__", "")
        if endpoint_name == "explore_experience_structured_data_patch":
            wrapper_index = index
        elif endpoint_name == "explore_experience":
            original_index = index

    if wrapper_index is None or original_index is None:
        return
    wrapper = router.routes.pop(wrapper_index)
    if wrapper_index < original_index:
        original_index -= 1
    router.routes.insert(original_index, wrapper)


_promote_route()
