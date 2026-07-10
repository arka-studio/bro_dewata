"""Install one shared public footer across customer-facing HTML responses.

The project currently renders many standalone templates. This middleware follows the
existing shared-navbar strategy: it replaces only the final page-level footer after
rendering and injects one namespaced footer component before the response is returned.
HTML fragments used for progressive page sections are passed through unchanged.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import re

import fastapi
from jinja2 import Environment, FileSystemLoader, select_autoescape
from starlette.responses import Response

from app.core.public_site_config import PUBLIC_SITE_CONFIG


_ORIGINAL_FASTAPI_INIT = fastapi.FastAPI.__init__
_TEMPLATE_ROOT = Path(__file__).resolve().parents[1] / "templates"
_TEMPLATE_ENV = Environment(
    loader=FileSystemLoader(str(_TEMPLATE_ROOT)),
    autoescape=select_autoescape(("html", "xml")),
)
_FOOTER_TEMPLATE = _TEMPLATE_ENV.get_template("partials/public/_site_footer.html")

_FOOTER_PATTERN = re.compile(r"\s*<footer\b[^>]*>.*?</footer>", re.IGNORECASE | re.DOTALL)
_HEAD_CLOSE_PATTERN = re.compile(r"</head>", re.IGNORECASE)
_BODY_CLOSE_PATTERN = re.compile(r"</body>", re.IGNORECASE)
_HTML_OPEN_PATTERN = re.compile(r"<html\b", re.IGNORECASE)
_BODY_OPEN_PATTERN = re.compile(r"<body\b", re.IGNORECASE)
_AUTH_FOOTER_ANCHOR = re.compile(
    r"(<div\s+class=[\"'][^\"']*\bauth-footer\b[^\"']*[\"'][^>]*>.*?</div>)",
    re.IGNORECASE | re.DOTALL,
)
_AUTH_PATHS = {"/login", "/register", "/forgot-password"}
_EXCLUDED_PREFIXES = (
    "/admin",
    "/api",
    "/static",
    "/vendor",
    "/docs",
    "/redoc",
    "/openapi.json",
)


def _should_rewrite_public_footer(request, content_type: str) -> bool:
    path = request.url.path or "/"
    if "text/html" not in (content_type or "").lower():
        return False
    if path == "/health" or path.startswith(_EXCLUDED_PREFIXES):
        return False
    if path.startswith("/driver") and not path.startswith("/driver/register"):
        return False
    return True


def _is_full_html_document(html_text: str) -> bool:
    """Return True only for complete HTML documents, never section fragments."""
    return bool(_HTML_OPEN_PATTERN.search(html_text) and _BODY_OPEN_PATTERN.search(html_text))


def _footer_variant(path: str) -> str:
    if path in _AUTH_PATHS:
        return "auth"
    if (
        path.startswith(("/payments", "/payment", "/account", "/driver/register"))
        or "/payment" in path
    ):
        return "minimal"
    if (
        "/booking" in path
        or path.endswith("/result")
        or path.startswith("/destinations/")
        or (path.startswith("/packages/") and not path.startswith("/packages/custom"))
        or (path.startswith("/transportation/rental/") and path != "/transportation/rental/")
    ):
        return "compact"
    return "full"


def _render_footer(variant: str) -> str:
    return _FOOTER_TEMPLATE.render(
        site=PUBLIC_SITE_CONFIG,
        variant=variant,
        year=datetime.now(timezone.utc).year,
    )


def _ensure_stylesheet(html_text: str) -> str:
    if "/static/css/site-footer.css" in html_text:
        return html_text
    stylesheet = (
        '<link rel="stylesheet" href="/static/css/site-footer.css?v=1" '
        'data-bd-site-footer-styles>'
    )
    html_text, count = _HEAD_CLOSE_PATTERN.subn(stylesheet + "\n</head>", html_text, count=1)
    return html_text if count else stylesheet + html_text


def _inject_before_body_close(html_text: str, footer_html: str) -> str:
    html_text, count = _BODY_CLOSE_PATTERN.subn(footer_html + "\n</body>", html_text, count=1)
    return html_text if count else html_text + footer_html


def _replace_last_page_footer(html_text: str, footer_html: str) -> tuple[str, bool]:
    """Replace only the final footer element and preserve component-level footers.

    Some public pages use semantic ``footer`` elements inside cards, dialogs, or other
    sections. Removing every footer can delete valid page content. The document footer
    is consistently the last footer element in the rendered HTML, so only that element
    is replaced.
    """
    matches = list(_FOOTER_PATTERN.finditer(html_text))
    if not matches:
        return html_text, False

    match = matches[-1]
    updated = html_text[: match.start()] + "\n" + footer_html + html_text[match.end() :]
    return updated, True


def _replace_public_footer(html_text: str, request) -> str:
    variant = _footer_variant(request.url.path or "/")
    footer_html = _render_footer(variant)
    html_text = _ensure_stylesheet(html_text)

    if variant == "auth":
        # Auth pages intentionally keep their viewport-focused layout. Embed the
        # minimal legal footer inside the existing card instead of extending it.
        html_text, count = _AUTH_FOOTER_ANCHOR.subn(
            lambda match: match.group(1) + "\n" + footer_html,
            html_text,
            count=1,
        )
        if count:
            return html_text

    html_text, replaced = _replace_last_page_footer(html_text, footer_html)
    if replaced:
        return html_text
    return _inject_before_body_close(html_text, footer_html)


def _response_with_body(response, body: bytes | str) -> Response:
    headers = dict(response.headers)
    headers.pop("content-length", None)
    return Response(
        content=body,
        status_code=response.status_code,
        headers=headers,
        media_type=getattr(response, "media_type", None),
        background=getattr(response, "background", None),
    )


async def _public_footer_middleware(request, call_next):
    response = await call_next(request)
    content_type = response.headers.get("content-type", "")
    if not _should_rewrite_public_footer(request, content_type):
        return response

    body = b""
    async for chunk in response.body_iterator:
        body += chunk

    try:
        html_text = body.decode("utf-8")
    except UnicodeDecodeError:
        return _response_with_body(response, body)

    # Progressive endpoints such as /home/sections/{section_name} return an HTML
    # fragment. Adding a stylesheet/footer makes the browser replace the intended
    # section with the injected element, so fragments must remain byte-for-byte intact.
    if not _is_full_html_document(html_text):
        return _response_with_body(response, body)

    updated_html = _replace_public_footer(html_text, request)
    return _response_with_body(response, updated_html)


def _is_public_footer_middleware(entry) -> bool:
    return getattr(entry, "kwargs", {}).get("dispatch") is _public_footer_middleware


def _promote_public_footer_middleware(app: fastapi.FastAPI) -> None:
    """Keep the footer middleware outermost after later route patches add middleware.

    Several account modules return HTML directly without calling the next middleware.
    Starlette builds middleware in reverse order, so the footer entry must be first in
    ``user_middleware`` to observe those direct responses.
    """
    footer_entries = [entry for entry in app.user_middleware if _is_public_footer_middleware(entry)]
    if not footer_entries:
        return
    other_entries = [entry for entry in app.user_middleware if not _is_public_footer_middleware(entry)]
    app.user_middleware[:] = footer_entries + other_entries


def _wrap_middleware_stack_builder(app: fastapi.FastAPI) -> None:
    if getattr(app.state, "brod_public_footer_stack_builder_wrapped", False):
        return

    original_builder = app.build_middleware_stack

    def build_middleware_stack_with_public_footer():
        # This runs on the first ASGI request, after app.main and every route patch
        # have finished registering their middleware.
        _promote_public_footer_middleware(app)
        return original_builder()

    app.build_middleware_stack = build_middleware_stack_with_public_footer
    app.state.brod_public_footer_stack_builder_wrapped = True


def _custom_fastapi_init(self, *args, **kwargs):
    _ORIGINAL_FASTAPI_INIT(self, *args, **kwargs)
    if not getattr(self.state, "brod_public_footer_middleware_registered", False):
        self.middleware("http")(_public_footer_middleware)
        self.state.brod_public_footer_middleware_registered = True
    _wrap_middleware_stack_builder(self)


fastapi.FastAPI.__init__ = _custom_fastapi_init
