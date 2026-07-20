from __future__ import annotations

import json

from fastapi.responses import HTMLResponse

from app.core.config import settings
from app.routes import public_package_routes as packages_routes


def _cards() -> list[dict]:
    return [
        {
            "name": "Ubud Culture Route",
            "description": "A private route through Ubud highlights.",
            "area": "Ubud",
            "cover_url": "/static/uploads/packages/ubud.webp",
            "href": "/packages/ubud-culture-route",
            "price": 1250000,
            "price_currency": "IDR",
        },
        {
            "name": "Uluwatu Sunset Route",
            "description": "A sunset-focused route in South Bali.",
            "area": "South Bali",
            "cover_url": "https://cdn.brodewata.com/packages/uluwatu.webp",
            "href": "/packages/uluwatu-sunset-route",
            "price": None,
            "price_currency": "IDR",
        },
    ]


def _graph_by_type(payload: dict, schema_type: str) -> dict:
    return next(item for item in payload["@graph"] if item.get("@type") == schema_type)


def test_packages_json_ld_contains_collection_breadcrumb_and_item_list(monkeypatch):
    monkeypatch.setattr(settings, "BASE_URL", "https://brodewata.com")

    payload = json.loads(packages_routes._packages_json_ld(_cards()))

    assert payload["@context"] == "https://schema.org"

    collection = _graph_by_type(payload, "CollectionPage")
    breadcrumb = _graph_by_type(payload, "BreadcrumbList")
    item_list = _graph_by_type(payload, "ItemList")
    organization = _graph_by_type(payload, "Organization")
    website = _graph_by_type(payload, "WebSite")

    assert collection["url"] == "https://brodewata.com/packages"
    assert collection["mainEntity"]["@id"] == item_list["@id"]
    assert collection["breadcrumb"]["@id"] == breadcrumb["@id"]
    assert website["publisher"]["@id"] == organization["@id"]
    assert organization["logo"]["url"].startswith("https://brodewata.com/")

    assert breadcrumb["itemListElement"] == [
        {
            "@type": "ListItem",
            "position": 1,
            "name": "Home",
            "item": "https://brodewata.com/",
        },
        {
            "@type": "ListItem",
            "position": 2,
            "name": "Packages",
            "item": "https://brodewata.com/packages",
        },
    ]

    assert item_list["numberOfItems"] == 2
    assert len(item_list["itemListElement"]) == 2

    first = item_list["itemListElement"][0]
    trip = first["item"]
    assert first["position"] == 1
    assert first["url"] == "https://brodewata.com/packages/ubud-culture-route"
    assert trip["@type"] == "TouristTrip"
    assert trip["provider"]["@id"] == organization["@id"]
    assert trip["itinerary"] == {"@type": "Place", "name": "Ubud"}
    assert trip["image"] == "https://brodewata.com/static/uploads/packages/ubud.webp"
    assert trip["offers"]["price"] == "1250000.00"
    assert trip["offers"]["priceCurrency"] == "IDR"

    second_trip = item_list["itemListElement"][1]["item"]
    assert second_trip["image"] == "https://cdn.brodewata.com/packages/uluwatu.webp"
    assert "offers" not in second_trip


def test_packages_json_ld_escapes_script_termination(monkeypatch):
    monkeypatch.setattr(settings, "BASE_URL", "https://brodewata.com")
    cards = _cards()
    cards[0]["description"] = "Safe text </script><script>alert(1)</script>"

    encoded = packages_routes._packages_json_ld(cards)

    assert "</script>" not in encoded
    assert "\\u003c/script\\u003e" in encoded
    parsed = json.loads(encoded)
    item_list = _graph_by_type(parsed, "ItemList")
    assert item_list["itemListElement"][0]["item"]["description"] == (
        "Safe text </script><script>alert(1)</script>"
    )


def test_json_ld_injection_only_changes_head_and_is_idempotent(monkeypatch):
    monkeypatch.setattr(settings, "BASE_URL", "https://brodewata.com")
    original = (
        "<!doctype html><html><head><title>Packages</title></head>"
        "<body><main id='content'>Visible page remains unchanged</main></body></html>"
    )
    response = HTMLResponse(original)
    json_ld = packages_routes._packages_json_ld(_cards())

    injected = packages_routes._inject_packages_json_ld(response, json_ld)
    first_html = injected.body.decode("utf-8")
    injected_again = packages_routes._inject_packages_json_ld(injected, json_ld)
    second_html = injected_again.body.decode("utf-8")

    assert first_html == second_html
    assert first_html.count('id="packages-json-ld"') == 1
    assert '<script id="packages-json-ld" type="application/ld+json">' in first_html
    assert first_html.split("</head>", 1)[1] == original.split("</head>", 1)[1]
    assert injected.headers["content-length"] == str(len(injected.body))
