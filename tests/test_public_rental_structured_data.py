from __future__ import annotations

import json
import re

from fastapi.responses import HTMLResponse

from app.core.config import settings
from app.routes import public_rental_structured_data_patch as rental_patch
from app.routes import rental_routes
from app.services.rental_structured_data_service import build_rental_structured_data


def _units() -> list[dict]:
    return [
        {
            "name": "Toyota Avanza",
            "slug": "toyota-avanza",
            "detail_url": "/transportation/rental/toyota-avanza",
            "description": "Automatic MPV for flexible Bali travel.",
            "unit_type": "MPV",
            "brand": "Toyota",
            "model": "Avanza",
            "cover_url": "/static/uploads/units/avanza.webp",
            "daily_price": 450000,
            "min_days": 2,
            "transmission": "Automatic",
            "fuel": "Petrol",
            "rental_type": "Self Drive",
            "passenger_capacity": 6,
            "luggage_capacity": 2,
        },
        {
            "name": "Premium SUV",
            "slug": "premium-suv",
            "detail_url": "/transportation/rental/premium-suv",
            "description": "Premium rental vehicle available after date confirmation.",
            "unit_type": "SUV",
            "brand": "",
            "model": "",
            "cover_url": "https://cdn.brodewata.com/rental/premium-suv.webp",
            "daily_price": 0,
            "min_days": 1,
            "transmission": "On request",
            "fuel": "On request",
            "rental_type": "Self Drive",
            "passenger_capacity": 5,
            "luggage_capacity": 3,
        },
    ]


def _payload(**overrides) -> dict:
    encoded = build_rental_structured_data(
        overrides.get("rental_units", _units()),
        title=overrides.get("title", "Car Rental in Bali | Bro Dewata"),
        description=overrides.get(
            "description",
            "Browse Bro Dewata rental units in Bali and compare vehicle features.",
        ),
        hero_image=overrides.get("hero_image", "/static/uploads/units/avanza.webp"),
        base_url=overrides.get("base_url", "https://brodewata.com"),
    )
    return json.loads(encoded)


def _by_id(payload: dict, entity_id: str) -> dict:
    return next(item for item in payload["@graph"] if item.get("@id") == entity_id)


def test_rental_uses_verified_business_identity_and_logo():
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


def test_rental_catalog_describes_published_units_and_real_daily_prices():
    payload = _payload()
    page_url = "https://brodewata.com/transportation/rental"
    organization_id = "https://brodewata.com/#organization"
    service = _by_id(payload, f"{page_url}#service")
    catalog = _by_id(payload, f"{page_url}#offers")

    assert service["@type"] == "Service"
    assert service["serviceType"] == "Self-drive car rental in Bali"
    assert service["category"] == "Car rental"
    assert service["provider"] == {"@id": organization_id}
    assert service["areaServed"]["name"] == "Bali"
    assert service["hasOfferCatalog"] == {"@id": catalog["@id"]}

    assert catalog["@type"] == "OfferCatalog"
    assert catalog["numberOfItems"] == 2
    assert len(catalog["itemListElement"]) == 2

    priced_offer = catalog["itemListElement"][0]
    assert priced_offer["@type"] == "Offer"
    assert priced_offer["url"] == f"{page_url}/toyota-avanza"
    assert priced_offer["seller"] == {"@id": organization_id}
    assert priced_offer["price"] == "450000.00"
    assert priced_offer["priceCurrency"] == "IDR"
    assert priced_offer["priceSpecification"] == {
        "@type": "UnitPriceSpecification",
        "price": "450000.00",
        "priceCurrency": "IDR",
        "unitText": "DAY",
    }
    assert "availability" not in priced_offer

    vehicle = priced_offer["itemOffered"]
    assert vehicle["@type"] == "Vehicle"
    assert vehicle["@id"] == f"{page_url}/toyota-avanza#vehicle"
    assert vehicle["brand"] == {"@type": "Brand", "name": "Toyota"}
    assert vehicle["model"] == "Avanza"
    assert vehicle["vehicleConfiguration"] == "MPV"
    assert vehicle["vehicleTransmission"] == "Automatic"
    assert vehicle["fuelType"] == "Petrol"
    assert vehicle["vehicleSeatingCapacity"]["value"] == 6
    assert vehicle["image"] == "https://brodewata.com/static/uploads/units/avanza.webp"

    on_request_offer = catalog["itemListElement"][1]
    assert on_request_offer["url"] == f"{page_url}/premium-suv"
    assert "price" not in on_request_offer
    assert "priceCurrency" not in on_request_offer
    assert "priceSpecification" not in on_request_offer
    assert "availability" not in on_request_offer
    assert on_request_offer["itemOffered"]["image"] == (
        "https://cdn.brodewata.com/rental/premium-suv.webp"
    )
    assert "brand" not in on_request_offer["itemOffered"]
    assert "vehicleTransmission" not in on_request_offer["itemOffered"]


def test_rental_collection_page_and_breadcrumb_are_connected():
    payload = _payload()
    page_url = "https://brodewata.com/transportation/rental"
    webpage = _by_id(payload, f"{page_url}#webpage")
    service = _by_id(payload, f"{page_url}#service")
    catalog = _by_id(payload, f"{page_url}#offers")
    breadcrumb = _by_id(payload, f"{page_url}#breadcrumb")

    assert webpage["@type"] == "CollectionPage"
    assert webpage["about"] == {"@id": service["@id"]}
    assert webpage["mainEntity"] == {"@id": service["@id"]}
    assert webpage["hasPart"] == {"@id": catalog["@id"]}
    assert webpage["publisher"] == {"@id": "https://brodewata.com/#organization"}
    assert webpage["breadcrumb"] == {"@id": breadcrumb["@id"]}
    assert webpage["primaryImageOfPage"] == {"@id": f"{page_url}#primaryimage"}

    assert [item["name"] for item in breadcrumb["itemListElement"]] == [
        "Home",
        "Transportation",
        "Car Rental",
    ]
    assert breadcrumb["itemListElement"][-1]["item"] == page_url


def test_rental_json_ld_is_safe_inside_script_element():
    encoded = build_rental_structured_data(
        _units(),
        title="Rental </script><script>alert(1)</script>",
        description="Daily rental & vehicle <catalog>",
        hero_image="https://cdn.brodewata.com/rental.webp?a=1&b=2",
        base_url="https://brodewata.com",
    )

    assert "</script>" not in encoded
    assert "<catalog>" not in encoded
    assert "\\u003c/script\\u003e" in encoded
    assert "\\u0026" in encoded

    payload = json.loads(encoded)
    webpage = _by_id(payload, "https://brodewata.com/transportation/rental#webpage")
    assert webpage["name"] == "Rental </script><script>alert(1)</script>"


def test_rental_injection_changes_only_head_and_is_idempotent(monkeypatch):
    monkeypatch.setattr(settings, "BASE_URL", "https://brodewata.com")
    original = """<!doctype html><html><head><title>Rental</title></head>
<body><main><img id="hero-unit-image" src="https://cdn.brodewata.com/rental.webp?a=1&amp;b=2"><section id="available-units">Visible rental cards</section></main></body></html>"""
    response = HTMLResponse(original)

    injected = rental_patch._inject_rental_json_ld(
        response,
        rental_units=_units(),
        featured_unit={"cover_url": "https://cdn.brodewata.com/rental.webp?a=1&b=2"},
    )
    first_html = injected.body.decode("utf-8")
    injected_again = rental_patch._inject_rental_json_ld(
        injected,
        rental_units=_units(),
        featured_unit={"cover_url": "https://cdn.brodewata.com/rental.webp?a=1&b=2"},
    )
    second_html = injected_again.body.decode("utf-8")

    assert first_html == second_html
    assert first_html.count('id="rental-json-ld"') == 1
    assert first_html.split("</head>", 1)[1] == original.split("</head>", 1)[1]
    assert injected.headers["content-length"] == str(len(injected.body))

    match = re.search(
        r'<script id="rental-json-ld" type="application/ld\+json">(.*?)</script>',
        first_html,
        flags=re.DOTALL,
    )
    assert match
    payload = json.loads(match.group(1))
    primary_image = _by_id(
        payload,
        "https://brodewata.com/transportation/rental#primaryimage",
    )
    assert primary_image["url"] == "https://cdn.brodewata.com/rental.webp?a=1&b=2"


def test_rental_structured_data_route_is_the_public_get_handler():
    endpoints = [
        getattr(getattr(route, "endpoint", None), "__name__", "")
        for route in rental_routes.router.routes
        if getattr(route, "path", None) == "/transportation/rental"
        and "GET" in (getattr(route, "methods", set()) or set())
    ]
    assert endpoints
    assert endpoints[0] == "rental_structured_data_patch"
