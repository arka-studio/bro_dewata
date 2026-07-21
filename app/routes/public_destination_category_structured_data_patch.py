from __future__ import annotations

import html
import json
import re
from typing import Any

from fastapi import Request
from fastapi.responses import HTMLResponse

from app.routes import public_destinations_progressive_patch
from app.services.destination_category_structured_data_service import (
    build_destination_category_structured_data,
)

router = public_destinations_progressive_patch.router
_original_category_landing = public_destinations_progressive_patch.progressive_category_landing

_JSON_LD_RE = re.compile(
    r"<script\b(?=[^>]*\btype=[\"']application/ld\+json[\"'])[^>]*>.*?</script>",
    flags=re.IGNORECASE | re.DOTALL,
)
_TITLE_RE = re.compile(r"<title>(.*?)</title>", flags=re.IGNORECASE | re.DOTALL)
_DESCRIPTION_RE = re.compile(
    r"<meta\b(?=[^>]*\bname=[\"']description[\"'])[^>]*\bcontent=[\"']([^\"']*)[\"'][^>]*>",
    flags=re.IGNORECASE,
)


def _first_match(pattern: re.Pattern[str], page_html: str, fallback: str = "") -> str:
    match = pattern.search(page_html)
    if not match:
        return fallback
    return html.unescape(match.group(1)).strip() or fallback


async def _initial_destination_cards(category_slug: str) -> tuple[list[dict[str, Any]], str]:
    try:
        response = await public_destinations_progressive_patch.progressive_category_data(
            category_slug=category_slug,
            offset=0,
            limit=public_destinations_progressive_patch.PAGE_SIZE,
        )
        body = getattr(response, "body", b"")
        if not body:
            raise ValueError("empty category data response")
        payload = json.loads(body.decode("utf-8"))
        return list(payload.get("destinations") or []), str(payload.get("category_label") or "")
    except Exception:
        _query, _tipe_produk, category_label = public_destinations_progressive_patch._category_query(
            category_slug
        )
        return [], category_label


def replace_destination_category_json_ld(
    page_html: str,
    *,
    category_slug: str,
    category_label: str,
    destinations: list[dict[str, Any]] | None = None,
) -> str:
    """Replace only JSON-LD in the head and preserve all visible markup."""
    title = _first_match(
        _TITLE_RE,
        page_html,
        f"{category_label or 'Bali'} Destinations | Bro Dewata",
    )
    description = _first_match(
        _DESCRIPTION_RE,
        page_html,
        f"Discover {(category_label or 'Bali destinations').lower()} in Bali with Bro Dewata.",
    )
    primary_image = next(
        (str(item.get("image") or "").strip() for item in destinations or [] if item.get("image")),
        "",
    )

    json_ld = build_destination_category_structured_data(
        category_slug=category_slug,
        category_label=category_label,
        title=title,
        description=description,
        destinations=destinations or [],
        primary_image=primary_image,
    )
    script = (
        '<script id="destination-category-json-ld" type="application/ld+json">'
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


@router.get("/{category_slug}", response_class=HTMLResponse)
async def destination_category_structured_data_patch(request: Request, category_slug: str):
    response = await _original_category_landing(request, category_slug)
    body = getattr(response, "body", b"")
    if not body:
        return response

    destinations, category_label = await _initial_destination_cards(category_slug)
    page_html = body.decode("utf-8") if isinstance(body, (bytes, bytearray)) else str(body)
    updated = replace_destination_category_json_ld(
        page_html,
        category_slug=category_slug,
        category_label=category_label,
        destinations=destinations,
    )
    response.body = updated.encode("utf-8")
    response.headers["content-length"] = str(len(response.body))
    return response


def _promote_route() -> None:
    wrapper_index = None
    original_index = None
    for index, route in enumerate(router.routes):
        endpoint_name = getattr(getattr(route, "endpoint", None), "__name__", "")
        if endpoint_name == "destination_category_structured_data_patch":
            wrapper_index = index
        elif endpoint_name == "progressive_category_landing":
            original_index = index

    if wrapper_index is None or original_index is None:
        return
    wrapper = router.routes.pop(wrapper_index)
    if wrapper_index < original_index:
        original_index -= 1
    router.routes.insert(original_index, wrapper)


_promote_route()
