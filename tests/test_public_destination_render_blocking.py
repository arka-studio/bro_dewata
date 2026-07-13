from pathlib import Path

from app.routes import public_destination_detail_gallery_patch as detail_patch
from app.routes import public_destination_image_variant_patch as variant_patch
from app.routes import public_destination_render_blocking_patch as render_patch
from app.routes import public_destination_shared_nav_patch as nav_patch
from app.routes import public_destinations


ROOT = Path(__file__).resolve().parents[1]


def test_destination_head_removes_runtime_tailwind_and_blocking_fonts():
    template = (ROOT / "app/templates/public/destination_detail.html").read_text(encoding="utf-8")

    optimized = render_patch.optimize_destination_head(template)

    assert "cdn.tailwindcss.com" not in optimized
    assert 'id="tailwind-config"' not in optimized
    assert 'href="/static/css/tailwind.min.css?v=' in optimized
    assert 'id="destination-static-tailwind-compat"' in optimized

    assert (
        'href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap" '
        'media="print" onload="this.media=\'all\'"'
    ) in optimized
    assert (
        'href="https://fonts.googleapis.com/css2?family=Material+Symbols+Outlined:wght,FILL@100..700,0..1&display=swap" '
        'media="print" onload="this.media=\'all\'"'
    ) in optimized

    blocking_inter = (
        '<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap" '
        'rel="stylesheet"/>'
    )
    blocking_symbols = (
        '<link href="https://fonts.googleapis.com/css2?family=Material+Symbols+Outlined:wght,FILL@100..700,0..1&display=swap" '
        'rel="stylesheet"/>'
    )
    assert blocking_inter not in optimized
    assert blocking_symbols not in optimized


def test_destination_head_optimization_is_idempotent():
    html = """
    <html><head>
    <script src="https://cdn.tailwindcss.com"></script>
    <script id="tailwind-config">tailwind.config = {}</script>
    <style>body { margin: 0; }</style>
    </head><body></body></html>
    """

    first = render_patch.optimize_destination_head(html)
    second = render_patch.optimize_destination_head(first)

    assert first == second
    assert first.count('id="destination-static-tailwind-compat"') == 1
    assert first.count('/static/css/tailwind.min.css') == 1


def test_gallery_compatibility_css_keeps_mobile_and_desktop_layouts():
    css = render_patch._COMPATIBILITY_STYLE

    assert ".bd-detail-gallery" in css
    assert "height: 400px" in css
    assert "grid-template-columns: repeat(4" in css
    assert ".bd-detail-gallery-main.md\:col-span-4" in css
    assert ".bd-detail-gallery > .hidden" in css
    assert "display: grid" in css
    assert ".bd-detail-gallery-mobile-strip" in detail_patch._GALLERY_STYLE


def test_static_tailwind_asset_exists():
    asset = ROOT / "static/css/tailwind.min.css"

    assert asset.exists()
    assert asset.stat().st_size > 10_000


def test_destination_pipeline_preserves_render_blocking_and_nav_wrappers():
    detail_routes = [
        route
        for route in public_destinations.router.routes
        if getattr(route, "path", None) == "/{category_slug}/{property_slug}"
        and "GET" in (getattr(route, "methods", set()) or set())
    ]

    assert detail_routes
    assert detail_routes[0].endpoint.__name__ == "destination_detail_with_image_variants"
    assert detail_patch._inject_detail_html.__name__ == "_inject_detail_html_with_server_variants"
    assert variant_patch._original_inject_detail_html.__name__ == "_inject_detail_html_with_shared_nav"
    assert nav_patch._original_inject_detail_html.__name__ == "_inject_detail_html_without_render_blockers"
