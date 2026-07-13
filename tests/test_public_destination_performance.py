from app.routes import public_destination_performance_patch as performance
from app.routes import public_destinations


def _place() -> dict:
    return {
        "slug": "sample-destination",
        "nama_tempat": "Sample Destination",
        "images": [
            "https://cdn.brodewata.com/sample/hero.webp",
            "https://cdn.brodewata.com/sample/thumb.webp",
        ],
        "enrichment": {
            "image_items": [
                {
                    "url": "https://cdn.brodewata.com/sample/hero.webp",
                    "width": 1920,
                    "height": 1440,
                },
                {
                    "url": "https://cdn.brodewata.com/sample/thumb.webp",
                    "width": 1200,
                    "height": 900,
                },
            ]
        },
    }


def test_runtime_tailwind_is_replaced_by_production_css():
    html = """
    <head>
      <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet"/>
      <link href="https://fonts.googleapis.com/css2?family=Material+Symbols+Outlined:wght,FILL@100..700,0..1&display=swap" rel="stylesheet"/>
      <script src="https://cdn.tailwindcss.com?plugins=forms,container-queries"></script>
      <script id="tailwind-config">tailwind.config = {theme: {}}</script>
    </head>
    """

    optimized = performance._replace_runtime_resources(html)

    assert "cdn.tailwindcss.com" not in optimized
    assert 'href="/static/css/tailwind.min.css?v=' in optimized
    assert 'media="print" onload="this.media=\'all\'"' in optimized


def test_gallery_is_server_rendered_with_lcp_and_lazy_image_hints():
    html = """
    <!-- Hero Gallery -->
    <div class="old-gallery">old</div>
    <div class="grid grid-cols-1 lg:grid-cols-3 gap-10">
    """

    optimized = performance._replace_gallery(html, _place(), "Sample Destination")

    assert 'id="bd-gallery-main-image"' in optimized
    assert 'fetchpriority="high"' in optimized
    assert 'loading="eager"' in optimized
    assert 'width="1920"' in optimized
    assert 'height="1440"' in optimized
    assert 'data-bd-gallery-src="https://cdn.brodewata.com/sample/thumb.webp"' in optimized
    assert 'loading="lazy"' in optimized
    assert "old-gallery" not in optimized


def test_google_maps_script_is_loaded_near_the_map_only():
    html = (
        '<div id="destination-map"></div>'
        '<script async defer src="https://maps.googleapis.com/maps/api/js?key=test-key&callback=initMap"></script>'
    )

    optimized = performance._lazy_load_map(html)

    assert 'id="destination-map-lazy-loader"' in optimized
    assert "IntersectionObserver" in optimized
    assert "rootMargin:'400px 0px'" in optimized
    assert '<script async defer src="https://maps.googleapis.com' not in optimized


def test_destination_theme_keeps_legacy_page_specific_visual_tokens():
    css = performance._PAGE_THEME_STYLE

    assert "--ds-primary: 0 110 46" in css
    assert ".bg-surface-variant" in css
    assert ".border-surface-variant" in css
    assert ".text-\\[\\#F59E0B\\]" in css
    assert "blur(24px)" in css


def test_optimized_detail_route_precedes_legacy_detail_routes():
    get_detail_routes = [
        route
        for route in public_destinations.router.routes
        if getattr(route, "path", None) == "/{category_slug}/{property_slug}"
        and "GET" in (getattr(route, "methods", set()) or set())
    ]

    assert get_detail_routes
    assert get_detail_routes[0].endpoint.__name__ == "destination_detail_performance"
