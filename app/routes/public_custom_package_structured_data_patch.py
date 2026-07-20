from __future__ import annotations

import html
import re
from html.parser import HTMLParser
from typing import Any

from fastapi import Request
from fastapi.responses import HTMLResponse

from app.routes import admin_packages
from app.routes.public_custom_package_mobile_summary_spacing_patch import (
    custom_package_builder_mobile_summary_spacing_patch,
)
from app.services.custom_package_structured_data_service import (
    build_custom_package_structured_data,
)

router = admin_packages.router

_TITLE_RE = re.compile(r"<title>(.*?)</title>", flags=re.IGNORECASE | re.DOTALL)
_DESCRIPTION_RE = re.compile(
    r"<meta\b(?=[^>]*\bname=[\"']description[\"'])[^>]*\bcontent=[\"']([^\"']*)[\"'][^>]*>",
    flags=re.IGNORECASE,
)

_CUSTOM_PACKAGE_TITLE = "Custom Bali Package Builder | Bro Dewata"
_CUSTOM_PACKAGE_DESCRIPTION = (
    "Build a custom Bali itinerary with your own destinations, private transport, "
    "and route estimate."
)
_CUSTOM_PACKAGE_FALLBACK_HERO = "/static/uploads/units/tier-standart-b04bf6.webp"


class _CustomPackageMarkupParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.destinations: list[dict[str, Any]] = []
        self.tiers: list[dict[str, Any]] = []
        self.hero_image = ""
        self._destination: dict[str, Any] | None = None
        self._tier: dict[str, Any] | None = None
        self._capture: str | None = None
        self._capture_parts: list[str] = []

    @staticmethod
    def _attrs(attrs: list[tuple[str, str | None]]) -> dict[str, str]:
        return {key: str(value or "") for key, value in attrs}

    @staticmethod
    def _classes(attrs: dict[str, str]) -> set[str]:
        return {item for item in attrs.get("class", "").split() if item}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = self._attrs(attrs)
        classes = self._classes(values)

        if tag == "article" and "dest-card" in classes:
            self._destination = {
                "name": values.get("data-name", ""),
                "category": values.get("data-category", ""),
                "region": values.get("data-region", ""),
                "url": "",
                "image": "",
            }
            return

        if tag == "article" and "tier-card" in classes:
            self._tier = {
                "id": values.get("data-tier", ""),
                "label": "",
                "description": "",
                "price_10h": values.get("data-price", ""),
                "image": values.get("data-image", ""),
            }
            return

        if tag == "a" and self._destination is not None and "dest-title-link" in classes:
            self._destination["url"] = values.get("href", "")

        if tag == "img":
            source = values.get("src", "")
            if values.get("id") == "summary-tier-image" and source:
                self.hero_image = source
            if self._destination is not None and source and not self._destination.get("image"):
                self._destination["image"] = source
            if self._tier is not None and source and not self._tier.get("image"):
                self._tier["image"] = source

        if self._tier is not None and tag == "h3":
            self._capture = "tier-label"
            self._capture_parts = []
        elif self._tier is not None and tag == "p" and not self._tier.get("description"):
            self._capture = "tier-description"
            self._capture_parts = []

    def handle_data(self, data: str) -> None:
        if self._capture:
            self._capture_parts.append(data)

    def handle_endtag(self, tag: str) -> None:
        if self._capture == "tier-label" and tag == "h3" and self._tier is not None:
            self._tier["label"] = " ".join("".join(self._capture_parts).split())
            self._capture = None
            self._capture_parts = []
        elif self._capture == "tier-description" and tag == "p" and self._tier is not None:
            self._tier["description"] = " ".join("".join(self._capture_parts).split())
            self._capture = None
            self._capture_parts = []

        if tag == "article" and self._destination is not None:
            if self._destination.get("name"):
                self.destinations.append(self._destination)
            self._destination = None
            return

        if tag == "article" and self._tier is not None:
            if self._tier.get("label"):
                self.tiers.append(self._tier)
            self._tier = None


def _first_match(pattern: re.Pattern[str], page_html: str, fallback: str) -> str:
    match = pattern.search(page_html)
    if not match:
        return fallback
    return html.unescape(match.group(1)).strip() or fallback


def _extract_custom_package_markup(page_html: str) -> _CustomPackageMarkupParser:
    parser = _CustomPackageMarkupParser()
    parser.feed(page_html)
    parser.close()
    return parser


def _inject_custom_package_json_ld(response):
    marker = 'id="custom-package-json-ld"'
    body = getattr(response, "body", b"")
    if not body:
        return response

    page_html = body.decode("utf-8") if isinstance(body, (bytes, bytearray)) else str(body)
    if marker in page_html or "</head>" not in page_html:
        return response

    parsed = _extract_custom_package_markup(page_html)
    title = _first_match(_TITLE_RE, page_html, _CUSTOM_PACKAGE_TITLE)
    description = _first_match(
        _DESCRIPTION_RE,
        page_html,
        _CUSTOM_PACKAGE_DESCRIPTION,
    )
    hero_image = (
        parsed.hero_image
        or next((tier.get("image") for tier in parsed.tiers if tier.get("image")), "")
        or _CUSTOM_PACKAGE_FALLBACK_HERO
    )

    json_ld = build_custom_package_structured_data(
        title=title,
        description=description,
        destinations=parsed.destinations,
        tiers=parsed.tiers,
        hero_image=hero_image,
    )
    script = (
        '<script id="custom-package-json-ld" type="application/ld+json">'
        f"{json_ld}</script>\n"
    )
    updated = page_html.replace("</head>", f"{script}</head>", 1)
    response.body = updated.encode("utf-8")
    response.headers["content-length"] = str(len(response.body))
    return response


@router.get("/packages/custom", response_class=HTMLResponse, tags=["Public Custom Package"])
async def custom_package_structured_data_patch(request: Request):
    response = await custom_package_builder_mobile_summary_spacing_patch(request)
    return _inject_custom_package_json_ld(response)


def _promote_route() -> None:
    wrapper_index = None
    for index, route in enumerate(router.routes):
        endpoint_name = getattr(getattr(route, "endpoint", None), "__name__", "")
        if endpoint_name == "custom_package_structured_data_patch":
            wrapper_index = index
            break

    if wrapper_index is None:
        return
    wrapper = router.routes.pop(wrapper_index)
    router.routes.insert(0, wrapper)


_promote_route()
