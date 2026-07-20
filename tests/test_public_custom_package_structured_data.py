from __future__ import annotations

import json
import re

from fastapi.responses import HTMLResponse

from app.core.config import settings
from app.routes import admin_packages
from app.routes import public_custom_package_structured_data_patch as custom_patch
from app.services.custom_package_structured_data_service import (
    build_custom_package_structured_data,
)


def _destinations() -> list[dict]:
    return [
        {
            "name": "Tirta Empul Temple",
            "category": "Temple",
            "region": "Tampaksiring, Gianyar",
            "url": "/destinations/temple/tirta-empul-temple",
            "image": "/static/uploads/destinations/tirta-empul.webp",
        },
        {
            "name": "Tegallalang Rice Terrace",
            "category": "Tourist Attraction",
            "region": "Tegallalang, Gianyar",
            "url": "https://brodewata.com/destinations/tourist-attraction/tegallalang-rice-terrace",
            "image": "https://cdn.brodewata.com/destinations/tegallalang.webp",
        },
    ]


def _tiers() -> list[dict]:
    return [
        {
            "id": "standart",
            "label": "Standard MPV",
            "description": "Private Bali transport with a local driver.",
            "price_10h": 650000,
            "image": "/static/uploads/units/tier-standart-b04bf6.webp",
        },
        {
            "id": "luxury",
            "label": "Luxury SUV",
            "description": "Premium private transport for custom Bali routes.",
            "price_10h": 0,
            "image": "https://cdn.brodewata.com/units/luxury.webp",
        },
    ]


def _payload(**overrides) -> dict:
    encoded = build_custom_package_structured_data(
        title=overrides.get("title", "Custom Bali Package Builder | Bro Dewata"),
        description=overrides.get(
            "description",
            "Build a custom Bali itinerary with destinations and private transport.",
        ),
        destinations=overrides.get("destinations", _destinations()),
        tiers=overrides.get("tiers", _tiers()),
        hero_image=overrides.get(
            "hero_image",
            "/static/uploads/units/tier-standart-b04bf6.webp",
        ),
        base_url=overrides.get("base_url", "https://brodewata.com"),
    )
    return json.loads(encoded)


def _by_id(payload: dict, entity_id: str) -> dict:
    return next(item for item in payload["@graph"] if item.get("@id") == entity_id)


def test_custom_package_uses_verified_business_identity_and_logo():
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


def test_custom_package_describes_service_destinations_and_transport_tiers():
    payload = _payload()
    page_url = "https://brodewata.com/packages/custom"
    organization_id = "https://brodewata.com/#organization"
    service = _by_id(payload, f"{page_url}#service")
    destinations = _by_id(payload, f"{page_url}#destination-options")
    catalog = _by_id(payload, f"{page_url}#transport-catalog")

    assert service["@type"] == "Service"
    assert service["serviceType"] == "Custom Bali itinerary and private tour planning"
    assert service["category"] == "Custom travel planning"
    assert service["provider"] == {"@id": organization_id}
    assert service["areaServed"]["name"] == "Bali"
    assert service["hasOfferCatalog"] == {"@id": catalog["@id"]}

    assert destinations["@type"] == "ItemList"
    assert destinations["numberOfItems"] == 2
    assert [item["item"]["name"] for item in destinations["itemListElement"]] == [
        "Tirta Empul Temple",
        "Tegallalang Rice Terrace",
    ]
    first_place = destinations["itemListElement"][0]["item"]
    assert first_place["url"] == (
        "https://brodewata.com/destinations/temple/tirta-empul-temple"
    )
    assert first_place["image"] == (
        "https://brodewata.com/static/uploads/destinations/tirta-empul.webp"
    )
    assert first_place["address"] == "Tampaksiring, Gianyar"

    assert catalog["@type"] == "OfferCatalog"
    assert catalog["numberOfItems"] == 2
    priced_offer = catalog["itemListElement"][0]
    assert priced_offer["@type"] == "Offer"
    assert priced_offer["seller"] == {"@id": organization_id}
    assert priced_offer["price"] == "650000.00"
    assert priced_offer["priceCurrency"] == "IDR"
    assert priced_offer["priceSpecification"] == {
        "@type": "UnitPriceSpecification",
        "price": "650000.00",
        "priceCurrency": "IDR",
        "referenceQuantity": {
            "@type": "QuantitativeValue",
            "value": 10,
            "unitCode": "HUR",
            "unitText": "hour",
        },
    }
    assert "availability" not in priced_offer
    assert priced_offer["itemOffered"]["image"] == (
        "https://brodewata.com/static/uploads/units/tier-standart-b04bf6.webp"
    )

    on_request_offer = catalog["itemListElement"][1]
    assert "price" not in on_request_offer
    assert "priceCurrency" not in on_request_offer
    assert "priceSpecification" not in on_request_offer
    assert "availability" not in on_request_offer


def test_custom_package_webpage_howto_and_breadcrumb_are_connected():
    payload = _payload()
    page_url = "https://brodewata.com/packages/custom"
    webpage = _by_id(payload, f"{page_url}#webpage")
    service = _by_id(payload, f"{page_url}#service")
    catalog = _by_id(payload, f"{page_url}#transport-catalog")
    destinations = _by_id(payload, f"{page_url}#destination-options")
    howto = _by_id(payload, f"{page_url}#howto")
    breadcrumb = _by_id(payload, f"{page_url}#breadcrumb")

    assert webpage["@type"] == "WebPage"
    assert webpage["about"] == {"@id": service["@id"]}
    assert webpage["mainEntity"] == {"@id": service["@id"]}
    assert webpage["hasPart"] == [
        {"@id": catalog["@id"]},
        {"@id": destinations["@id"]},
        {"@id": howto["@id"]},
    ]
    assert webpage["publisher"] == {"@id": "https://brodewata.com/#organization"}
    assert webpage["breadcrumb"] == {"@id": breadcrumb["@id"]}
    assert webpage["primaryImageOfPage"] == {"@id": f"{page_url}#primaryimage"}

    assert howto["@type"] == "HowTo"
    assert len(howto["step"]) == 5
    assert [step["position"] for step in howto["step"]] == [1, 2, 3, 4, 5]
    assert howto["step"][-1]["url"] == f"{page_url}#review"

    assert [item["name"] for item in breadcrumb["itemListElement"]] == [
        "Home",
        "Packages",
        "Custom Package",
    ]
    assert breadcrumb["itemListElement"][-1]["item"] == page_url


def test_custom_package_json_ld_is_safe_inside_script_element():
    encoded = build_custom_package_structured_data(
        title="Custom </script><script>alert(1)</script>",
        description="Build routes & transport <service>",
        destinations=_destinations(),
        tiers=_tiers(),
        hero_image="https://cdn.brodewata.com/custom.webp?a=1&b=2",
        base_url="https://brodewata.com",
    )

    assert "</script>" not in encoded
    assert "<service>" not in encoded
    assert "\\u003c/script\\u003e" in encoded
    assert "\\u0026" in encoded

    payload = json.loads(encoded)
    webpage = _by_id(payload, "https://brodewata.com/packages/custom#webpage")
    assert webpage["name"] == "Custom </script><script>alert(1)</script>"


def test_custom_package_injection_extracts_visible_options_and_changes_only_head(monkeypatch):
    monkeypatch.setattr(settings, "BASE_URL", "https://brodewata.com")
    original = """<!doctype html><html><head><title>Custom Bali Package Builder | Bro Dewata</title><meta name="description" content="Build a custom Bali itinerary."></head>
<body><main><article class="dest-card" data-name="Tirta Empul Temple" data-category="temple" data-region="Gianyar"><div><img src="/dest.webp"></div><a class="dest-title-link" href="/destinations/temple/tirta-empul-temple">Tirta Empul Temple</a></article><div id="tier-list"><article class="tier-card" data-tier="standart" data-price="650000" data-image="/tier.webp"><div><img src="/tier.webp"></div><h3>Standard MPV</h3><p>Private transport with driver.</p></article></div><aside id="review"><img id="summary-tier-image" src="/tier.webp"></aside></main></body></html>"""
    response = HTMLResponse(original)

    injected = custom_patch._inject_custom_package_json_ld(response)
    first_html = injected.body.decode("utf-8")
    injected_again = custom_patch._inject_custom_package_json_ld(injected)
    second_html = injected_again.body.decode("utf-8")

    assert first_html == second_html
    assert first_html.count('id="custom-package-json-ld"') == 1
    assert first_html.split("</head>", 1)[1] == original.split("</head>", 1)[1]
    assert injected.headers["content-length"] == str(len(injected.body))

    match = re.search(
        r'<script id="custom-package-json-ld" type="application/ld\+json">(.*?)</script>',
        first_html,
        flags=re.DOTALL,
    )
    assert match
    payload = json.loads(match.group(1))
    destination_list = _by_id(
        payload,
        "https://brodewata.com/packages/custom#destination-options",
    )
    catalog = _by_id(
        payload,
        "https://brodewata.com/packages/custom#transport-catalog",
    )
    primary_image = _by_id(
        payload,
        "https://brodewata.com/packages/custom#primaryimage",
    )

    assert destination_list["numberOfItems"] == 1
    assert destination_list["itemListElement"][0]["item"]["name"] == "Tirta Empul Temple"
    assert catalog["numberOfItems"] == 1
    assert catalog["itemListElement"][0]["price"] == "650000.00"
    assert primary_image["url"] == "https://brodewata.com/tier.webp"


def test_custom_package_structured_data_route_is_first_public_get_handler():
    endpoints = [
        getattr(getattr(route, "endpoint", None), "__name__", "")
        for route in admin_packages.router.routes
        if getattr(route, "path", None) == "/packages/custom"
        and "GET" in (getattr(route, "methods", set()) or set())
    ]
    assert endpoints
    assert endpoints[0] == "custom_package_structured_data_patch"
