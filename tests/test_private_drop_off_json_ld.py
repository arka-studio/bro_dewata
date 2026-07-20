from __future__ import annotations

import json
import re

from fastapi.responses import HTMLResponse

from app.core.config import settings
from app.routes import dropoff_routes
from app.services.private_drop_off_structured_data_service import (
    build_private_drop_off_structured_data,
)


def _payload(**overrides) -> dict:
    encoded = build_private_drop_off_structured_data(
        title=overrides.get(
            "title",
            "Private Drop Off Across Bali | Bro Dewata",
        ),
        description=overrides.get(
            "description",
            "Book private point to point transport across Bali.",
        ),
        hero_image=overrides.get(
            "hero_image",
            "/static/uploads/units/tier-premium-a5db3e.webp",
        ),
        base_url=overrides.get("base_url", "https://brodewata.com"),
    )
    return json.loads(encoded)


def _by_id(payload: dict, entity_id: str) -> dict:
    return next(item for item in payload["@graph"] if item.get("@id") == entity_id)


def test_private_drop_off_uses_verified_business_identity_and_logo():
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


def test_private_drop_off_graph_describes_dynamic_point_to_point_service():
    payload = _payload()
    page_url = "https://brodewata.com/transportation/private-drop-off"
    organization_id = "https://brodewata.com/#organization"
    service = _by_id(payload, f"{page_url}#service")
    catalog = _by_id(payload, f"{page_url}#offers")

    assert service["@type"] == "Service"
    assert service["serviceType"] == "Private point-to-point transportation in Bali"
    assert service["category"] == "Private ground transportation"
    assert service["provider"] == {"@id": organization_id}
    assert service["areaServed"] == {
        "@type": "AdministrativeArea",
        "name": "Bali",
    }
    assert service["hasOfferCatalog"] == {"@id": catalog["@id"]}

    assert catalog["@type"] == "OfferCatalog"
    assert len(catalog["itemListElement"]) == 1
    offer = catalog["itemListElement"][0]
    assert offer["@type"] == "Offer"
    assert offer["url"] == f"{page_url}#dropoff-widget"
    assert offer["seller"] == {"@id": organization_id}
    assert "price" not in offer
    assert "priceCurrency" not in offer

    item_offered = offer["itemOffered"]
    assert item_offered["@type"] == "Service"
    assert item_offered["name"] == "Private Point-to-Point Bali Transfer"
    assert item_offered["provider"] == {"@id": organization_id}
    assert item_offered["areaServed"]["name"] == "Bali"


def test_private_drop_off_webpage_and_breadcrumb_are_connected():
    payload = _payload()
    page_url = "https://brodewata.com/transportation/private-drop-off"
    webpage = _by_id(payload, f"{page_url}#webpage")
    service = _by_id(payload, f"{page_url}#service")
    breadcrumb = _by_id(payload, f"{page_url}#breadcrumb")

    assert webpage["@type"] == "WebPage"
    assert webpage["about"] == {"@id": service["@id"]}
    assert webpage["mainEntity"] == {"@id": service["@id"]}
    assert webpage["publisher"] == {"@id": "https://brodewata.com/#organization"}
    assert webpage["breadcrumb"] == {"@id": breadcrumb["@id"]}
    assert webpage["primaryImageOfPage"] == {"@id": f"{page_url}#primaryimage"}

    assert [item["name"] for item in breadcrumb["itemListElement"]] == [
        "Home",
        "Transportation",
        "Private Drop Off",
    ]
    assert breadcrumb["itemListElement"][-1]["item"] == page_url


def test_private_drop_off_json_ld_is_safe_inside_script_element():
    encoded = build_private_drop_off_structured_data(
        title="Drop Off </script><script>alert(1)</script>",
        description="Private route & luggage <service>",
        hero_image="https://cdn.brodewata.com/dropoff.webp?a=1&b=2",
        base_url="https://brodewata.com",
    )

    assert "</script>" not in encoded
    assert "<service>" not in encoded
    assert "\\u003c/script\\u003e" in encoded
    assert "\\u0026" in encoded

    payload = json.loads(encoded)
    webpage = _by_id(
        payload,
        "https://brodewata.com/transportation/private-drop-off#webpage",
    )
    assert webpage["name"] == "Drop Off </script><script>alert(1)</script>"


def test_private_drop_off_injection_changes_only_head_and_is_idempotent(monkeypatch):
    monkeypatch.setattr(settings, "BASE_URL", "https://brodewata.com")
    original = """<!doctype html><html><head><title>Private Drop Off</title></head>
<body><main><img alt="Private drop off service in Bali" src="https://cdn.brodewata.com/dropoff.webp?a=1&amp;b=2"><section id="dropoff-widget">Visible form</section></main></body></html>"""
    response = HTMLResponse(original)

    injected = dropoff_routes._inject_private_drop_off_json_ld(response)
    first_html = injected.body.decode("utf-8")
    injected_again = dropoff_routes._inject_private_drop_off_json_ld(injected)
    second_html = injected_again.body.decode("utf-8")

    assert first_html == second_html
    assert first_html.count('id="private-drop-off-json-ld"') == 1
    assert first_html.split("</head>", 1)[1] == original.split("</head>", 1)[1]
    assert injected.headers["content-length"] == str(len(injected.body))

    match = re.search(
        r'<script id="private-drop-off-json-ld" type="application/ld\+json">(.*?)</script>',
        first_html,
        flags=re.DOTALL,
    )
    assert match
    payload = json.loads(match.group(1))
    primary_image = _by_id(
        payload,
        "https://brodewata.com/transportation/private-drop-off#primaryimage",
    )
    assert primary_image["url"] == "https://cdn.brodewata.com/dropoff.webp?a=1&b=2"
