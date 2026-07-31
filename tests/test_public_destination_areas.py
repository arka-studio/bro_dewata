import json
import re
from pathlib import Path

from app.routes import public_destinations


ROOT = Path(__file__).resolve().parents[1]


def test_public_destinations_hub_route_registered():
    routes = [route.path for route in public_destinations.router.routes]
    assert "/" in routes


def test_public_destination_area_route_registered():
    routes = [route.path for route in public_destinations.router.routes]
    assert "/areas/{area_slug}" in routes


def test_public_destination_area_route_precedes_generic_category_routes():
    routes = [route.path for route in public_destinations.router.routes]
    area_index = routes.index("/areas/{area_slug}")
    assert all(
        idx > area_index
        for idx, path in enumerate(routes)
        if path.startswith("/{category_slug}")
    ), "Destination area route must come before generic category routes."


def test_destinations_templates_exist():
    assert (ROOT / "app/templates/public/destinations.html").exists()
    assert (ROOT / "app/templates/public/destination_area.html").exists()


def test_destinations_hub_json_ld_is_valid_and_matches_rendered_areas():
    template = public_destinations.templates.env.get_template(
        "public/destinations.html"
    )
    areas = [
        {
            "name": "Ubud",
            "href": "/destinations/areas/ubud",
            "short_description": "Culture and nature around Ubud.",
            "image_url": "/static/uploads/ubud.webp",
            "property_count": 12,
        },
        {
            "name": "Nusa Dua",
            "href": "/destinations/areas/nusa-dua",
            "short_description": "",
            "image_url": "https://cdn.example/nusa-dua.webp",
            "property_count": 8,
        },
    ]
    html = template.render(
        title="Bali Destinations | Bro Dewata",
        description="Browse Bali destination areas.",
        hero_title="Bali Destination Areas",
        hero_subtitle="Explore Bali.",
        areas=areas,
    )

    match = re.search(
        r'<script id="destinations-hub-json-ld" type="application/ld\+json">'
        r"(.*?)</script>",
        html,
        flags=re.DOTALL,
    )
    assert match is not None
    payload = json.loads(match.group(1))
    graph = payload["@graph"]
    page = next(item for item in graph if item["@type"] == "CollectionPage")
    item_list = next(item for item in graph if item["@type"] == "ItemList")
    breadcrumb = next(item for item in graph if item["@type"] == "BreadcrumbList")

    assert page["mainEntity"]["@id"] == item_list["@id"]
    assert item_list["numberOfItems"] == 2
    assert [item["position"] for item in item_list["itemListElement"]] == [1, 2]
    assert item_list["itemListElement"][0]["item"]["name"] == "Ubud"
    assert item_list["itemListElement"][0]["item"]["image"].endswith(
        "/static/uploads/ubud.webp"
    )
    assert (
        item_list["itemListElement"][1]["item"]["image"]
        == "https://cdn.example/nusa-dua.webp"
    )
    assert breadcrumb["itemListElement"][-1]["name"] == "Destinations"
