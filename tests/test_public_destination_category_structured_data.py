from __future__ import annotations

import json
import re

from app.routes import public_destination_category_structured_data_patch as category_patch
from app.routes import public_destinations_progressive_patch
from app.services.destination_category_structured_data_service import (
    build_destination_category_structured_data,
)


def _destinations() -> list[dict]:
    return [
        {
            "name": "Pemulan Bali Farm Cooking School",
            "slug": "pemulan-bali-farm-cooking-school-ubud",
            "location": "Gianyar, Bali",
            "description": "A farm cooking experience in Ubud.",
            "image": "/static/uploads/destinations/pemulan.webp",
            "href": "/destinations/food/pemulan-bali-farm-cooking-school-ubud",
            "rating": "4.9",
            "reviews": 1250,
        },
        {
            "name": "Bali Food Experience",
            "slug": "bali-food-experience",
            "location": "Denpasar, Bali",
            "description": "Discover Balinese food and local culinary traditions.",
            "image": "https://cdn.brodewata.com/destinations/food.webp",
            "href": "https://brodewata.com/destinations/food/bali-food-experience",
            "rating": "4.8",
            "reviews": 400,
        },
    ]


def _payload(**overrides) -> dict:
    encoded = build_destination_category_structured_data(
        category_slug=overrides.get("category_slug", "food"),
        category_label=overrides.get("category_label", "Food"),
        title=overrides.get("title", "Explore Bali Destinations | Bro Dewata"),
        description=overrides.get(
            "description",
            "Discover food destinations in Bali with Bro Dewata.",
        ),
        destinations=overrides.get("destinations", _destinations()),
        primary_image=overrides.get(
            "primary_image",
            "/static/uploads/destinations/pemulan.webp",
        ),
        base_url=overrides.get("base_url", "https://brodewata.com"),
    )
    return json.loads(encoded)


def _by_id(payload: dict, entity_id: str) -> dict:
    return next(item for item in payload["@graph"] if item.get("@id") == entity_id)


def test_destination_category_uses_verified_business_identity_and_logo():
    payload = _payload()
    organization = _by_id(payload, "https://brodewata.com/#organization")
    logo = _by_id(payload, "https://brodewata.com/#logo")

    assert organization["@type"] == "TravelAgency"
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
    assert organization["logo"] == {"@id": "https://brodewata.com/#logo"}
    assert logo["url"] == (
        "https://brodewata.com/static/uploads/logos/LOGO%20VERTIKAL.webp"
    )


def test_destination_category_itemlist_uses_places_without_product_or_review_markup():
    payload = _payload()
    page_url = "https://brodewata.com/destinations/food"
    item_list = _by_id(payload, f"{page_url}#destination-list")

    assert item_list["@type"] == "ItemList"
    assert item_list["numberOfItems"] == 2
    assert item_list["itemListOrder"] == "https://schema.org/ItemListOrderAscending"

    first = item_list["itemListElement"][0]
    assert first["@type"] == "ListItem"
    assert first["position"] == 1
    assert first["item"] == {
        "@type": "Place",
        "@id": (
            "https://brodewata.com/destinations/food/"
            "pemulan-bali-farm-cooking-school-ubud#place"
        ),
        "url": (
            "https://brodewata.com/destinations/food/"
            "pemulan-bali-farm-cooking-school-ubud"
        ),
        "name": "Pemulan Bali Farm Cooking School",
        "containedInPlace": {
            "@type": "AdministrativeArea",
            "name": "Bali",
        },
        "description": "A farm cooking experience in Ubud.",
        "image": "https://brodewata.com/static/uploads/destinations/pemulan.webp",
        "address": "Gianyar, Bali",
    }

    serialized = json.dumps(payload)
    assert "aggregateRating" not in serialized
    assert '"review"' not in serialized
    assert '"reviews"' not in serialized
    assert '"Product"' not in serialized
    assert '"Offer"' not in serialized
    assert '"TouristTrip"' not in serialized
    assert "4.9" not in serialized
    assert "1250" not in serialized


def test_destination_category_collection_faq_and_breadcrumb_are_connected():
    payload = _payload()
    page_url = "https://brodewata.com/destinations/food"
    webpage = _by_id(payload, f"{page_url}#webpage")
    item_list = _by_id(payload, f"{page_url}#destination-list")
    faq = _by_id(payload, f"{page_url}#faq")
    breadcrumb = _by_id(payload, f"{page_url}#breadcrumb")
    primary_image = _by_id(payload, f"{page_url}#primaryimage")

    assert webpage["@type"] == "CollectionPage"
    assert webpage["url"] == page_url
    assert webpage["isPartOf"] == {"@id": "https://brodewata.com/#website"}
    assert webpage["publisher"] == {"@id": "https://brodewata.com/#organization"}
    assert webpage["breadcrumb"] == {"@id": breadcrumb["@id"]}
    assert webpage["mainEntity"] == {"@id": item_list["@id"]}
    assert webpage["hasPart"] == [
        {"@id": item_list["@id"]},
        {"@id": faq["@id"]},
    ]
    assert webpage["primaryImageOfPage"] == {"@id": primary_image["@id"]}
    assert primary_image["url"] == (
        "https://brodewata.com/static/uploads/destinations/pemulan.webp"
    )

    assert faq["@type"] == "FAQPage"
    assert [item["name"] for item in faq["mainEntity"]] == [
        "What can I find in this category?",
        "Are these places suitable for a day trip?",
        "Can I combine these destinations with a private tour?",
    ]
    assert "Food theme" in faq["mainEntity"][0]["acceptedAnswer"]["text"]

    assert [item["name"] for item in breadcrumb["itemListElement"]] == [
        "Home",
        "Explore Experiences",
        "Food Destinations",
    ]
    assert breadcrumb["itemListElement"][-1]["item"] == page_url


def test_destination_category_json_ld_is_safe_inside_script_element():
    encoded = build_destination_category_structured_data(
        category_slug="food",
        category_label="Food",
        title="Food </script><script>alert(1)</script>",
        description="Food & destinations <collection>",
        destinations=_destinations(),
        primary_image="https://cdn.brodewata.com/food.webp?a=1&b=2",
        base_url="https://brodewata.com",
    )

    assert "</script>" not in encoded
    assert "<collection>" not in encoded
    assert "\\u003c/script\\u003e" in encoded
    assert "\\u0026" in encoded

    payload = json.loads(encoded)
    webpage = _by_id(payload, "https://brodewata.com/destinations/food#webpage")
    assert webpage["name"] == "Food </script><script>alert(1)</script>"


def test_destination_category_replacement_changes_only_head_and_is_idempotent(monkeypatch):
    monkeypatch.setattr(
        "app.services.destination_category_structured_data_service.settings.BASE_URL",
        "https://brodewata.com",
    )
    original = """<!doctype html><html><head><title>Food Destinations in Bali | Bro Dewata</title><meta name="description" content="Discover food destinations in Bali."></head>
<body><main><div id="destinationsGrid"><div class="initial-skeleton">Visible UI</div></div><script>window.progressiveLoading=true;</script></main></body></html>"""

    first_html = category_patch.replace_destination_category_json_ld(
        original,
        category_slug="food",
        category_label="Food",
        destinations=_destinations(),
    )
    second_html = category_patch.replace_destination_category_json_ld(
        first_html,
        category_slug="food",
        category_label="Food",
        destinations=_destinations(),
    )

    assert first_html == second_html
    assert first_html.count('id="destination-category-json-ld"') == 1
    assert first_html.split("</head>", 1)[1] == original.split("</head>", 1)[1]
    assert "window.progressiveLoading=true" in first_html
    assert "initial-skeleton" in first_html

    match = re.search(
        r'<script id="destination-category-json-ld" type="application/ld\+json">(.*?)</script>',
        first_html,
        flags=re.DOTALL,
    )
    assert match
    payload = json.loads(match.group(1))
    item_list = _by_id(
        payload,
        "https://brodewata.com/destinations/food#destination-list",
    )
    assert item_list["numberOfItems"] == 2


def test_destination_category_entity_ignores_query_parameters():
    payload = _payload()
    webpage = _by_id(payload, "https://brodewata.com/destinations/food#webpage")
    assert webpage["url"] == "https://brodewata.com/destinations/food"
    assert "?" not in webpage["url"]


def test_destination_category_structured_data_route_is_first_category_handler():
    endpoints = [
        getattr(getattr(route, "endpoint", None), "__name__", "")
        for route in public_destinations_progressive_patch.router.routes
        if getattr(route, "path", None) == "/{category_slug}"
        and "GET" in (getattr(route, "methods", set()) or set())
    ]
    assert endpoints
    assert endpoints[0] == "destination_category_structured_data_patch"
