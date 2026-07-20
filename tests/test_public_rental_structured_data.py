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


def _types(entity: dict) -> set[str]:
    value = entity.get("@type")
    if isinstance(value, list):
        return {str(item) for item in value}
    return {str(value)} if value else set()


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


def test_priced_rental_is_product_vehicle_with_direct_offer_relationship():
    payload = _payload()
    page_url = "https://brodewata.com/transportation/rental"
    organization_id = "https://brodewata.com/#organization"
    product_id = f"{page_url}/toyota-avanza#vehicle"
    offer_id = f"{page_url}/toyota-avanza#offer"

    service = _by_id(payload, f"{page_url}#service")
    catalog = _by_id(payload, f"{page_url}#offers")
    product = _by_id(payload, product_id)
    offer = _by_id(payload, offer_id)

    assert service["@type"] == "Service"
    assert service["serviceType"] == "Self-drive car rental in Bali"
    assert service["category"] == "Car rental"
    assert service["provider"] == {"@id": organization_id}
    assert service["areaServed"]["name"] == "Bali"
    assert service["hasOfferCatalog"] == {"@id": catalog["@id"]}

    assert catalog["@type"] == "OfferCatalog"
    assert catalog["numberOfItems"] == 1
    assert catalog["itemListElement"] == [
        {"@type": "Offer", "@id": offer_id}
    ]

    assert _types(product) == {"Product", "Vehicle"}
    assert product["name"] == "Toyota Avanza"
    assert product["sku"] == "toyota-avanza"
    assert product["url"] == f"{page_url}/toyota-avanza"
    assert product["offers"] == {"@id": offer_id}
    assert product["brand"] == {"@type": "Brand", "name": "Toyota"}
    assert product["model"] == "Avanza"
    assert product["category"] == "MPV"
    assert product["vehicleConfiguration"] == "MPV"
    assert product["vehicleTransmission"] == "Automatic"
    assert product["fuelType"] == "Petrol"
    assert product["vehicleSeatingCapacity"]["value"] == 6
    assert product["image"] == "https://brodewata.com/static/uploads/units/avanza.webp"

    assert offer["@type"] == "Offer"
    assert offer["url"] == f"{page_url}/toyota-avanza"
    assert offer["seller"] == {"@id": organization_id}
    assert offer["itemOffered"] == {"@id": product_id}
    assert offer["price"] == "450000.00"
    assert offer["priceCurrency"] == "IDR"
    assert offer["priceSpecification"] == {
        "@type": "UnitPriceSpecification",
        "price": "450000.00",
        "priceCurrency": "IDR",
        "unitText": "DAY",
    }
    assert "availability" not in offer


def test_on_request_unit_is_excluded_from_product_rich_result_entities():
    payload = _payload()
    page_url = "https://brodewata.com/transportation/rental"
    graph = payload["@graph"]

    assert not any(item.get("@id") == f"{page_url}/premium-suv#vehicle" for item in graph)
    assert not any(item.get("@id") == f"{page_url}/premium-suv#offer" for item in graph)
    assert not any(item.get("name") == "Premium SUV" for item in graph)

    products = [item for item in graph if "Product" in _types(item)]
    assert [item["name"] for item in products] == ["Toyota Avanza"]


def test_all_on_request_units_leave_service_page_valid_without_product_entities():
    payload = _payload(rental_units=[_units()[1]])
    page_url = "https://brodewata.com/transportation/rental"
    graph = payload["@graph"]
    service = _by_id(payload, f"{page_url}#service")
    webpage = _by_id(payload, f"{page_url}#webpage")

    assert "hasOfferCatalog" not in service
    assert "hasPart" not in webpage
    assert not any(item.get("@id") == f"{page_url}#offers" for item in graph)
    assert not any(
        _types(item).intersection({"Product", "Vehicle", "Offer"})
        for item in graph
    )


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
