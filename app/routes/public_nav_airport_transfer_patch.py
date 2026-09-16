"""Ensure the shared public navbar exposes the Bali airport transfer route."""

from __future__ import annotations

import re

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse

NAV_MARKER = "public-nav-airport-transfer-v1"
_PACKAGES_LINK_RE = re.compile(
    r'<a class="bd-nav-link(?: active)?" href="/packages">Packages</a>'
)
_AIRPORT_LINK = '<a class="bd-nav-link" href="/transportation/airport-transfer">Airport Transfer</a>'


def inject_airport_transfer_nav(page_html: str) -> str:
    """Insert Airport Transfer before Packages in the shared desktop/mobile nav."""
    if NAV_MARKER in page_html:
        return page_html

    matches = list(_PACKAGES_LINK_RE.finditer(page_html))
    if not matches:
        return page_html

    # The shared public navbar renders the same Packages link in desktop and mobile
    # navigation. Replace both occurrences while preserving Packages' active class.
    updated = _PACKAGES_LINK_RE.sub(
        lambda match: f'{_AIRPORT_LINK}\n{match.group(0)}',
        page_html,
        count=2,
    )

    if updated == page_html:
        return page_html

    return updated.replace(
        '<nav class="bd-desktop-nav"',
        f'<nav data-nav-patch="{NAV_MARKER}" class="bd-desktop-nav"',
        1,
    )


async def public_nav_airport_transfer_patch(request: Request, call_next):
    """Patch the final rendered public HTML after the shared navbar is generated."""
    response = await call_next(request)
    content_type = response.headers.get("content-type", "")
    if "text/html" not in content_type.lower():
        return response

    body = getattr(response, "body", b"")
    if not body:
        return response

    page_html = body.decode("utf-8") if isinstance(body, (bytes, bytearray)) else str(body)
    content = inject_airport_transfer_nav(page_html)
    if content == page_html:
        return response

    headers = dict(response.headers)
    headers.pop("content-length", None)
    return HTMLResponse(content=content, status_code=response.status_code, headers=headers)


def install_public_nav_airport_transfer_patch(app: FastAPI) -> None:
    """Install exactly one final-response navbar patch."""
    if getattr(app.state, "public_nav_airport_transfer_installed", False):
        return
    app.middleware("http")(public_nav_airport_transfer_patch)
    app.state.public_nav_airport_transfer_installed = True
