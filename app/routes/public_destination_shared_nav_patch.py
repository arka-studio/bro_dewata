from __future__ import annotations

import re

from app.routes import public_destination_detail_gallery_patch as detail_patch

_STANDALONE_NAV_RE = re.compile(
    r"\s*<!-- TopNavBar -->\s*<nav\b[^>]*>.*?</nav>",
    flags=re.DOTALL,
)
_BODY_PADDING_RE = re.compile(
    r'(<body\s+class=")([^"]*?)\bpt-20\b([^" ]*(?:\s+[^"]*)?)(")'
)


def use_shared_public_nav(html: str) -> str:
    """Replace the destination-only navbar with the global public navbar slot."""
    if '<header class="site-header"></header>' in html:
        return html

    html, count = _STANDALONE_NAV_RE.subn(
        '\n<header class="site-header"></header>',
        html,
        count=1,
    )
    if not count:
        return html

    # The previous navbar was fixed and required pt-20 on <body>. The shared
    # public navbar is sticky and remains in normal document flow, so retaining
    # that padding creates the large empty band seen on mobile.
    html = html.replace(
        '<body class="bg-background text-on-background font-body-md antialiased pt-20">',
        '<body class="bg-background text-on-background font-body-md antialiased">',
        1,
    )
    return html


_original_inject_detail_html = detail_patch._inject_detail_html


def _inject_detail_html_with_shared_nav(*args, **kwargs):
    rendered = _original_inject_detail_html(*args, **kwargs)
    return use_shared_public_nav(rendered)


# This wrapper is imported after the render-blocking patch. It preserves the
# optimized head, gallery, enrichment, SEO, and JSON-LD, then exposes the same
# navbar placeholder used by the rest of the public site. The global middleware
# in app.__init__ replaces that placeholder with the auth-aware public navbar.
detail_patch._inject_detail_html = _inject_detail_html_with_shared_nav
