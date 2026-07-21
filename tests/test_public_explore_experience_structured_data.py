from __future__ import annotations

import json
import re

from app.routes import public_explore_experience
from app.routes import public_explore_experience_structured_data_patch as explore_patch
from app.services.explore_experience_structured_data_service import (
    build_explore_experience_structured_data,
)


def _categories() -> list[dict]:
    return [
        {
            "category_name": "Food",
            "category_slug": "food",
            "href": "/destinations/food",
            "best_property_name": "Pemulan Bali Farm Cooking School",
            "rating": "4.9",
            "review_count": 1250,
            "location": "Gianyar, Bali",
            "description": "Representative destination description.",
            "image": "/static/uploads/destinations/pemulan.webp",
        },
        {
            "category_name": "Temple",
            "category_slug": "temple",
            "href": "https://brodewata.com/destinations/temple",
            "best_property_name": "Tirta Empul Temple",
            "rating": "4.7",
            "review_count": 3200,
            "location": "Gianyar, Bali",
            "description": "Another representative destination description.",
            "image": "https://cdn.brodewata.com/destinations/tirta-empul.webp",
        },
    ]


def _payload(**overrides) -> dict:
    encoded = build_explore_experience_structured_data(
        title=overrides.get(
            "title",
            "Bali Travel Experiences & Destinations - Bro Dewata",
        ),
        description=overrides.get(
            "description",
            "Explore curated Bali travel experiences, attractions, and destinations.",
        ),
        categories=overrides.get("categories", _categories()),
        primary_image=overrides.get(
            "primary_image",
            "/static/uploads/destinations/pemulan.webp",
        ),
        base_url=overrides.get("base_url", "https://brodewata.com"),
    )
    return json.loads(encoded)


def _by_id(payload: dict, entity_id: str) -> dict:
    return next(item for item in payload["@graph"] if item.get("@id") == entity_id)


def test_explore_uses_verified_business_identity_and_logo():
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


def test_explore_category_list_uses_collection_pages_without_rating_or_product_markup():
    payload = _payload()
    page_url = "https://brodewata.com/explore-experience"
    category_list = _by_id(payload, f"{page_url}#category-list")

    assert category_list["@type"] == "ItemList"
    assert category_list["numberOfItems"] == 2
    assert category_list["itemListOrder"] == "https://schema.org/ItemListUnordered"

    first = category_list["itemListElement"][0]
    assert first["@type"] == "ListItem"
    assert first["position"] == 1
    assert first["item"] == {
        "@type": "CollectionPage",
        "@id": "https://brodewata.com/destinations/food#collection",
        "url": "https://brodewata.com/destinations/food",
        "name": "Food Experiences in Bali",
        "description": "Explore Food destinations and travel experiences in Bali.",
        "isPartOf": {"@id": "https://brodewata.com/#website"},
        "about": {"@type": "Thing", "name": "Food"},
        "inLanguage": "en",
        "image": "https://brodewata.com/static/uploads/destinations/pemulan.webp",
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
    assert "Pemulan Bali Farm Cooking School" not in serialized


def test_explore_collection_page_itemlist_and_breadcrumb_are_connected():
    payload = _payload()
    page_url = "https://brodewata.com/explore-experience"
    webpage = _by_id(payload, f"{page_url}#webpage")
    category_list = _by_id(payload, f"{page_url}#category-list")
    breadcrumb = _by_id(payload, f"{page_url}#breadcrumb")
    primary_image = _by_id(payload, f"{page_url}#primaryimage")

    assert webpage["@type"] == "CollectionPage"
    assert webpage["url"] == page_url
    assert webpage["isPartOf"] == {"@id": "https://brodewata.com/#website"}
    assert webpage["publisher"] == {"@id": "https://brodewata.com/#organization"}
    assert webpage["breadcrumb"] == {"@id": breadcrumb["@id"]}
    assert webpage["mainEntity"] == {"@id": category_list["@id"]}
    assert webpage["hasPart"] == {"@id": category_list["@id"]}
    assert webpage["primaryImageOfPage"] == {"@id": primary_image["@id"]}
    assert primary_image["url"] == (
        "https://brodewata.com/static/uploads/destinations/pemulan.webp"
    )

    assert [item["name"] for item in breadcrumb["itemListElement"]] == [
        "Home",
        "Explore Experiences",
    ]
    assert breadcrumb["itemListElement"][-1]["item"] == page_url


def test_explore_json_ld_is_safe_inside_script_element():
    encoded = build_explore_experience_structured_data(
        title="Explore </script><script>alert(1)</script>",
        description="Destinations & experiences <collection>",
        categories=_categories(),
        primary_image="https://cdn.brodewata.com/explore.webp?a=1&b=2",
        base_url="https://brodewata.com",
    )

    assert "</script>" not in encoded
    assert "<collection>" not in encoded
    assert "\\u003c/script\\u003e" in encoded
    assert "\\u0026" in encoded

    payload = json.loads(encoded)
    webpage = _by_id(payload, "https://brodewata.com/explore-experience#webpage")
    assert webpage["name"] == "Explore </script><script>alert(1)</script>"


def test_explore_replacement_changes_only_head_and_is_idempotent(monkeypatch):
    monkeypatch.setattr(
        "app.services.explore_experience_structured_data_service.settings.BASE_URL",
        "https://brodewata.com",
    )
    original = """<!doctype html><html><head><title>Bali Travel Experiences & Destinations - Bro Dewata</title><meta name="description" content="Explore Bali experiences."><script type="application/ld+json">{"@context":"https://schema.org","@type":"CollectionPage"}</script></head>
<body><main><section id="category-grid"><div class="initial-skeleton">Visible UI</div></section><script>window.progressiveLoading=true;</script></main></body></html>"""

    first_html = explore_patch.replace_explore_experience_json_ld(
        original,
        categories=_categories(),
    )
    second_html = explore_patch.replace_explore_experience_json_ld(
        first_html,
        categories=_categories(),
    )

    assert first_html == second_html
    assert first_html.count('id="explore-experience-json-ld"') == 1
    assert first_html.split("</head>", 1)[1] == original.split("</head>", 1)[1]
    assert "window.progressiveLoading=true" in first_html
    assert "initial-skeleton" in first_html

    match = re.search(
        r'<script id="explore-experience-json-ld" type="application/ld\+json">(.*?)</script>',
        first_html,
        flags=re.DOTALL,
    )
    assert match
    payload = json.loads(match.group(1))
    category_list = _by_id(
        payload,
        "https://brodewata.com/explore-experience#category-list",
    )
    assert category_list["numberOfItems"] == 2


def test_explore_query_does_not_change_canonical_entity():
    payload = _payload()
    webpage = _by_id(payload, "https://brodewata.com/explore-experience#webpage")
    assert webpage["url"] == "https://brodewata.com/explore-experience"
    assert "?" not in webpage["url"]


def test_explore_structured_data_route_is_the_public_get_handler():
    endpoints = [
        getattr(getattr(route, "endpoint", None), "__name__", "")
        for route in public_explore_experience.router.routes
        if getattr(route, "path", None) == "/explore-experience"
        and "GET" in (getattr(route, "methods", set()) or set())
    ]
    assert endpoints
    assert endpoints[0] == "explore_experience_structured_data_patch"
