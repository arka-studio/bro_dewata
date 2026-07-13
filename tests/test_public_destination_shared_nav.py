from pathlib import Path

from starlette.requests import Request

from app import _replace_public_nav
from app.routes import public_destination_detail_gallery_patch as detail_patch
from app.routes import public_destination_image_variant_patch as variant_patch
from app.routes import public_destination_shared_nav_patch as nav_patch


ROOT = Path(__file__).resolve().parents[1]


def _request() -> Request:
    path = "/destinations/food/pemulan-bali-farm-cooking-school-ubud"
    return Request(
        {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "GET",
            "scheme": "https",
            "path": path,
            "raw_path": path.encode("utf-8"),
            "query_string": b"",
            "headers": [],
            "client": ("testclient", 50000),
            "server": ("brodewata.com", 443),
        }
    )


def test_destination_standalone_nav_is_replaced_with_shared_slot():
    template = (ROOT / "app/templates/public/destination_detail.html").read_text(encoding="utf-8")

    transformed = nav_patch.use_shared_public_nav(template)

    assert '<header class="site-header"></header>' in transformed
    assert "<!-- TopNavBar -->" not in transformed
    assert '<nav class="bg-surface/90' not in transformed
    assert 'class="bg-background text-on-background font-body-md antialiased"' in transformed
    assert "antialiased pt-20" not in transformed


def test_global_middleware_builds_same_public_nav_for_destination():
    template = (ROOT / "app/templates/public/destination_detail.html").read_text(encoding="utf-8")
    transformed = nav_patch.use_shared_public_nav(template)

    rendered = _replace_public_nav(transformed, _request(), None)

    assert "bd-public-header" in rendered
    assert "bd-nav-container" in rendered
    assert "bd-desktop-nav" in rendered
    assert 'id="mobile-toggle"' in rendered
    assert 'id="mobile-menu"' in rendered
    assert 'href="/transportation"' in rendered
    assert 'href="/packages"' in rendered
    assert 'href="/login?next=' in rendered
    assert 'href="/register?next=' in rendered
    assert '<header class="site-header"></header>' not in rendered


def test_nav_wrapper_remains_inside_variant_pipeline():
    assert detail_patch._inject_detail_html.__name__ == "_inject_detail_html_with_server_variants"
    assert variant_patch._original_inject_detail_html.__name__ == "_inject_detail_html_with_shared_nav"

    original = nav_patch._original_inject_detail_html
    assert original.__name__ == "_inject_detail_html_without_render_blockers"
