from __future__ import annotations

import json
import re

from fastapi.responses import HTMLResponse

from app.core.config import settings
from app.routes import public_airport_transfer_routes as airport_routes
from app.services.airport_transfer_structured_data_service import (
    build_airport_transfer_structured_data,
)


def _payload(**overrides) -> dict:
    encoded = build_airport_transfer_structured_data(
        title=overrides.get("title", "Airport Transfer in Bali | Bro Dewata"),
        description=overrides.get(
            "description",
            "Book a private Bali airport transfer with clear route details.",
        ),
        hero_image=overrides.get(
            "hero_image",
            "/static/uploads/units/tier-luxury-e39e56.webp",
        ),
        base_url=overrides.get("base_url", "https://brodewata.com"),
    )
    return json.loads(encoded)


def _by_id(payload: dict, entity_id: str) -> dict:
    return next(item for item in payload["@graph"] if item.get("@id") == entity_id)


def test_airport_transfer_uses_verified_business_identity_and_logo():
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


def test_airport_transfer_graph_describes_service_airport_and_transfer_options():
    payload = _payload()
    service = _by_id(
        payload,
        "https://brodewata.com/transportation/airport-transfer#service",
    )
    airport = _by_id(
        payload,
        "https://brodewata.com/transportation/airport-transfer#airport-dps",
    )
    organization_id = "https://brodewata.com/#organization"

    assert service["@type"] == "Service"
    assert service["serviceType"] == "Private Bali airport transfer"
    assert service["provider"] == {"@id": organization_id}
    assert "mentions" not in service
    assert service["areaServed"]["name"] == "Bali"

    catalog = service["hasOfferCatalog"]
    assert catalog["@type"] == "OfferCatalog"
    assert len(catalog["itemListElement"]) == 2
    offered_names = [
        offer["itemOffered"]["name"] for offer in catalog["itemListElement"]
    ]
    assert offered_names == [
        "Bali Airport Arrival Transfer",
        "Bali Airport Departure Transfer",
    ]
    assert all("price" not in offer for offer in catalog["itemListElement"])
    assert all(
        offer["seller"] == {"@id": organization_id}
        for offer in catalog["itemListElement"]
    )
    assert all(
        "mentions" not in offer["itemOffered"]
        for offer in catalog["itemListElement"]
    )

    assert airport["@type"] == "Airport"
    assert airport["name"] == "I Gusti Ngurah Rai International Airport"
    assert airport["identifier"] == "DPS"


def test_airport_transfer_webpage_and_breadcrumb_are_connected():
    payload = _payload()
    page_url = "https://brodewata.com/transportation/airport-transfer"
    webpage = _by_id(payload, f"{page_url}#webpage")
    service = _by_id(payload, f"{page_url}#service")
    airport = _by_id(payload, f"{page_url}#airport-dps")
    breadcrumb = _by_id(payload, f"{page_url}#breadcrumb")

    assert webpage["@type"] == "WebPage"
    assert webpage["about"] == {"@id": service["@id"]}
    assert webpage["mainEntity"] == {"@id": service["@id"]}
    assert webpage["mentions"] == {"@id": airport["@id"]}
    assert webpage["publisher"] == {"@id": "https://brodewata.com/#organization"}
    assert webpage["breadcrumb"] == {"@id": breadcrumb["@id"]}
    assert webpage["primaryImageOfPage"] == {"@id": f"{page_url}#primaryimage"}

    assert [item["name"] for item in breadcrumb["itemListElement"]] == [
        "Home",
        "Transportation",
        "Airport Transfer",
    ]
    assert breadcrumb["itemListElement"][-1]["item"] == page_url


def test_airport_transfer_json_ld_is_safe_inside_script_element():
    encoded = build_airport_transfer_structured_data(
        title="Airport </script><script>alert(1)</script>",
        description="Arrival & departure <service>",
        hero_image="https://cdn.brodewata.com/airport.webp?a=1&b=2",
        base_url="https://brodewata.com",
    )

    assert "</script>" not in encoded
    assert "<service>" not in encoded
    assert "\\u003c/script\\u003e" in encoded
    assert "\\u0026" in encoded

    payload = json.loads(encoded)
    webpage = _by_id(
        payload,
        "https://brodewata.com/transportation/airport-transfer#webpage",
    )
    assert webpage["name"] == "Airport </script><script>alert(1)</script>"


def test_airport_transfer_injection_changes_only_head_and_is_idempotent(monkeypatch):
    monkeypatch.setattr(settings, "BASE_URL", "https://brodewata.com")
    original = """<!doctype html><html><head><title>Airport Transfer</title></head>
<body><main><img alt="Premium airport pickup in Bali" src="https://cdn.brodewata.com/airport.webp?a=1&amp;b=2"><section id="booking-widget">Visible form</section></main></body></html>"""
    response = HTMLResponse(original)

    injected = airport_routes._inject_airport_transfer_json_ld(response)
    first_html = injected.body.decode("utf-8")
    injected_again = airport_routes._inject_airport_transfer_json_ld(injected)
    second_html = injected_again.body.decode("utf-8")

    assert first_html == second_html
    assert first_html.count('id="airport-transfer-json-ld"') == 1
    assert first_html.split("</head>", 1)[1] == original.split("</head>", 1)[1]
    assert injected.headers["content-length"] == str(len(injected.body))

    match = re.search(
        r'<script id="airport-transfer-json-ld" type="application/ld\+json">(.*?)</script>',
        first_html,
        flags=re.DOTALL,
    )
    assert match
    payload = json.loads(match.group(1))
    primary_image = _by_id(
        payload,
        "https://brodewata.com/transportation/airport-transfer#primaryimage",
    )
    assert primary_image["url"] == "https://cdn.brodewata.com/airport.webp?a=1&b=2"
