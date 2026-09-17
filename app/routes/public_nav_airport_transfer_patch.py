"""Ensure the shared public navbar exposes the Bali airport transfer route."""

from __future__ import annotations

import re

from fastapi import FastAPI, Request
from starlette.responses import HTMLResponse, Response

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


def _response_with_body(response: Response, body: bytes | str) -> Response:
    """Rebuild a response after the body has been read/patched."""
    headers = dict(response.headers)
    headers.pop("content-length", None)
    return Response(
        content=body,
        status_code=response.status_code,
        headers=headers,
        media_type=getattr(response, "media_type", None),
        background=getattr(response, "background", None),
    )


async def _read_response_body(response: Response) -> bytes:
    """Read body from either .body or body_iterator (StreamingResponse)."""
    body = getattr(response, "body", None)
    if body is not None:
        if isinstance(body, (bytes, bytearray)):
            return bytes(body)
        return str(body).encode("utf-8")

    chunks: list[bytes] = []
    async for chunk in response.body_iterator:
        if isinstance(chunk, (bytes, bytearray)):
            chunks.append(bytes(chunk))
        else:
            chunks.append(str(chunk).encode("utf-8"))
    return b"".join(chunks)


async def public_nav_airport_transfer_patch(request: Request, call_next):
    """Patch the final rendered public HTML after the shared navbar is generated."""
    response = await call_next(request)
    content_type = response.headers.get("content-type", "")
    if "text/html" not in content_type.lower():
        return response

    body = await _read_response_body(response)
    if not body:
        return _response_with_body(response, body)

    try:
        page_html = body.decode("utf-8")
    except UnicodeDecodeError:
        return _response_with_body(response, body)

    content = inject_airport_transfer_nav(page_html)
    if content == page_html:
        return _response_with_body(response, body)

    return _response_with_body(response, content)


def install_public_nav_airport_transfer_patch(app: FastAPI) -> None:
    """Install exactly one final-response navbar patch."""
    if getattr(app.state, "public_nav_airport_transfer_installed", False):
        return
    app.middleware("http")(public_nav_airport_transfer_patch)
    app.state.public_nav_airport_transfer_installed = True
