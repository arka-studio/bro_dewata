from __future__ import annotations

import json

from fastapi.responses import HTMLResponse

from app.core.config import settings
from app.routes import public_package_routes as packages_routes
from app.services.packages_structured_data_service import build_packages_structured_data


def _cards() -> list[dict]:
    return [
        {
            "name": "Ubud Culture Route",
            "slug": "ubud-culture-route",
            "description": "A private route through Ubud highlights.",
            "area": "Ubud",
            "cover_url": "/static/uploads/packages/ubud.webp",
            "href": "/packages/ubud-culture-route",
            "price": 1250000,
            "price_currency": "IDR",
            "destinations": [
                {
                    "name": "Tirta Empul Temple",
                    "slug": "tirta-empul-temple",
                    "coordinates": [115.315, -8.415],
                    "sort_order": 2,
                },
                {
                    "name": "Tegallalang Rice Terrace",
                    "slug": "tegallalang-rice-terrace",
                    "coordinates": [115.279, -8.431],
                    "sort_order": 1,
                },
            ],
        },
        {
            "name": "Uluwatu Sunset Route",
            "slug": "uluwatu-sunset-route",
            "description": "A sunset-focused route in South Bali.",
            "area": "South Bali",
            "cover_url": "https://cdn.brodewata.com/packages/uluwatu.webp",
            "href": "/packages/uluwatu-sunset-route",
            "price": None,
            "price_currency": "IDR",
            "destinations": [],
        },
    ]


def _graph_by_type(payload: dict, schema_type: str) -> dict:
    return next(item for item in payload["@graph"] if item.get("@type") == schema_type)


def _graph_by_id(payload: dict, entity_id: str) -> dict:
    return next(item for item in payload["@graph"] if item.get("@id") == entity_id)


def test_packages_json_ld_contains_verified_business_collection_and_item_list(monkeypatch):
    monkeypatch.setattr(settings, "BASE_URL", "https://brodewata.com")

    payload = json.loads(packages_routes._packages_json_ld(_cards()))

    assert payload["@context"] == "https://schema.org"

    organization = _graph_by_id(payload, "https://brodewata.com/#organization")
    logo = _graph_by_id(payload, "https://brodewata.com/#logo")
    website = _graph_by_id(payload, "https://brodewata.com/#website")
    collection = _graph_by_id(payload, "https://brodewata.com/packages#webpage")
    breadcrumb = _graph_by_id(payload, "https://brodewata.com/packages#breadcrumb")
    item_list = _graph_by_id(payload, "https://brodewata.com/packages#itemlist")
    primary_image = _graph_by_id(payload, "https://brodewata.com/packages#primaryimage")

    assert organization["@type"] == "TravelAgency"
    assert organization["name"] == "Bro Dewata"
    assert organization["legalName"] == "PT BERSAMA BISA ADA"
    assert organization["telephone"] == "+6282340623108"
    assert organization["email"] == "mybrodewata@gmail.com"
    assert organization["currenciesAccepted"] == "IDR"
    assert "priceRange" not in organization
    assert organization["address"] == {
        "@type": "PostalAddress",
        "streetAddress": "Jl. Griya Anyar No. 25B, Pemogan",
        "addressLocality": "Denpasar",
        "addressRegion": "Bali",
        "postalCode": "80221",
        "addressCountry": "ID",
    }
    assert organization["contactPoint"]["availableLanguage"] == ["English", "Indonesian"]
    assert organization["logo"] == {"@id": logo["@id"]}
    assert logo["url"] == "https://brodewata.com/static/uploads/logos/LOGO%20VERTIKAL.webp"

    assert website["publisher"] == {"@id": organization["@id"]}
    assert collection["@type"] == "CollectionPage"
    assert collection["url"] == "https://brodewata.com/packages"
    assert collection["about"] == {"@id": organization["@id"]}
    assert collection["publisher"] == {"@id": organization["@id"]}
    assert collection["mainEntity"] == {"@id": item_list["@id"]}
    assert collection["hasPart"] == {"@id": item_list["@id"]}
    assert collection["breadcrumb"] == {"@id": breadcrumb["@id"]}
    assert collection["primaryImageOfPage"] == {"@id": primary_image["@id"]}
    assert primary_image["url"] == "https://brodewata.com/static/uploads/packages/ubud.webp"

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
    assert item_list["url"] == "https://brodewata.com/packages"
    assert len(item_list["itemListElement"]) == 2


def test_package_trip_contains_ordered_itinerary_and_offer(monkeypatch):
    monkeypatch.setattr(settings, "BASE_URL", "https://brodewata.com")
    payload = json.loads(build_packages_structured_data(_cards()))
    item_list = _graph_by_type(payload, "ItemList")

    first = item_list["itemListElement"][0]
    trip = first["item"]
    organization_id = "https://brodewata.com/#organization"

    assert first["position"] == 1
    assert first["name"] == "Ubud Culture Route"
    assert first["url"] == "https://brodewata.com/packages/ubud-culture-route"
    assert trip["@type"] == "TouristTrip"
    assert trip["identifier"] == "ubud-culture-route"
    assert trip["provider"] == {"@id": organization_id}
    assert trip["mainEntityOfPage"] == "https://brodewata.com/packages/ubud-culture-route"
    assert trip["image"] == "https://brodewata.com/static/uploads/packages/ubud.webp"

    itinerary = trip["itinerary"]
    assert itinerary["@type"] == "ItemList"
    assert itinerary["numberOfItems"] == 2
    first_place = itinerary["itemListElement"][0]["item"]
    second_place = itinerary["itemListElement"][1]["item"]
    assert first_place["name"] == "Tegallalang Rice Terrace"
    assert first_place["identifier"] == "tegallalang-rice-terrace"
    assert first_place["geo"] == {
        "@type": "GeoCoordinates",
        "longitude": 115.279,
        "latitude": -8.431,
    }
    assert second_place["name"] == "Tirta Empul Temple"

    assert trip["offers"] == {
        "@type": "Offer",
        "url": "https://brodewata.com/packages/ubud-culture-route",
        "price": "1250000.00",
        "priceCurrency": "IDR",
        "offeredBy": {"@id": organization_id},
        "seller": {"@id": organization_id},
    }

    second_trip = item_list["itemListElement"][1]["item"]
    assert second_trip["image"] == "https://cdn.brodewata.com/packages/uluwatu.webp"
    assert second_trip["itinerary"] == {"@type": "Place", "name": "South Bali"}
    assert "offers" not in second_trip


def test_packages_json_ld_escapes_script_termination(monkeypatch):
    monkeypatch.setattr(settings, "BASE_URL", "https://brodewata.com")
    cards = _cards()
    cards[0]["description"] = "Safe text </script><script>alert(1)</script> & Bali"

    encoded = packages_routes._packages_json_ld(cards)

    assert "</script>" not in encoded
    assert "\\u003c/script\\u003e" in encoded
    assert "\\u0026" in encoded
    parsed = json.loads(encoded)
    item_list = _graph_by_type(parsed, "ItemList")
    assert item_list["itemListElement"][0]["item"]["description"] == (
        "Safe text </script><script>alert(1)</script> & Bali"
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


def test_complete_packages_builder_is_mounted():
    assert packages_routes._packages_json_ld.__name__ == "_complete_packages_json_ld"
