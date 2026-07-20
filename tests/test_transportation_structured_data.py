from __future__ import annotations

import json
import re

from app.routes import admin_products
from app.routes import public_transportation_structured_data_patch as transportation_patch
from app.services.transportation_structured_data_service import (
    build_transportation_structured_data,
)


def _payload(**overrides):
    json_ld = build_transportation_structured_data(
        title=overrides.get(
            "title",
            "Bali Transportation, Car Rental & Transfer | Bro Dewata",
        ),
        description=overrides.get(
            "description",
            "Private Bali transportation, airport transfer, drop-off, and rental options.",
        ),
        hero_image=overrides.get(
            "hero_image",
            "/static/uploads/units/tier-luxury-e39e56.webp",
        ),
        base_url=overrides.get("base_url", "https://brodewata.com"),
    )
    return json.loads(json_ld)


def _by_id(payload: dict, entity_id: str) -> dict:
    return next(item for item in payload["@graph"] if item.get("@id") == entity_id)


def test_transportation_business_uses_verified_address_contact_and_logo():
    payload = _payload()
    organization = _by_id(payload, "https://brodewata.com/#organization")
    logo = _by_id(payload, "https://brodewata.com/#logo")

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
    assert organization["logo"] == {"@id": "https://brodewata.com/#logo"}
    assert logo["url"] == (
        "https://brodewata.com/static/uploads/logos/LOGO%20VERTIKAL.webp"
    )


def test_transportation_page_graph_connects_service_business_and_breadcrumb():
    payload = _payload()
    webpage = _by_id(payload, "https://brodewata.com/transportation#webpage")
    service = _by_id(payload, "https://brodewata.com/transportation#service")
    services = _by_id(payload, "https://brodewata.com/transportation#services")
    breadcrumb = _by_id(payload, "https://brodewata.com/transportation#breadcrumb")

    assert webpage["mainEntity"] == {
        "@id": "https://brodewata.com/transportation#service"
    }
    assert webpage["about"] == {
        "@id": "https://brodewata.com/transportation#service"
    }
    assert webpage["publisher"] == {"@id": "https://brodewata.com/#organization"}
    assert webpage["breadcrumb"] == {
        "@id": "https://brodewata.com/transportation#breadcrumb"
    }
    assert service["provider"] == {"@id": "https://brodewata.com/#organization"}
    assert service["areaServed"]["name"] == "Bali"
    assert services["numberOfItems"] == 3

    urls = [item["url"] for item in services["itemListElement"]]
    assert urls == [
        "https://brodewata.com/transportation/airport-transfer",
        "https://brodewata.com/transportation/private-drop-off",
        "https://brodewata.com/transportation/rental",
    ]
    assert breadcrumb["itemListElement"][1]["item"] == (
        "https://brodewata.com/transportation"
    )


def test_transportation_json_ld_is_safe_inside_script_element():
    json_ld = build_transportation_structured_data(
        title="Transport </script><script>alert(1)</script>",
        description="Airport & rental <service>",
        hero_image="https://cdn.brodewata.com/hero.webp?width=1200&quality=80",
        base_url="https://brodewata.com",
    )

    assert "</script>" not in json_ld
    assert "<service>" not in json_ld
    assert "\\u003c/script\\u003e" in json_ld
    assert "\\u0026" in json_ld
    parsed = json.loads(json_ld)
    webpage = _by_id(parsed, "https://brodewata.com/transportation#webpage")
    assert webpage["name"] == "Transport </script><script>alert(1)</script>"


def test_response_patch_changes_only_json_ld_in_head():
    original = """<!doctype html><html><head>
<title>Bali Transportation</title>
<meta name="description" content="Private Bali transport.">
<script type="application/ld+json">{"old":true}</script>
</head><body><main><img class="object-cover w-full h-full" src="/hero.webp">Visual content</main></body></html>"""

    updated = transportation_patch.replace_transportation_json_ld(original)

    assert updated.split("</head>", 1)[1] == original.split("</head>", 1)[1]
    assert updated.count('type="application/ld+json"') == 1
    assert updated.count('id="transportation-json-ld"') == 1
    assert '{"old":true}' not in updated

    match = re.search(
        r'<script id="transportation-json-ld" type="application/ld\+json">(.*?)</script>',
        updated,
        flags=re.DOTALL,
    )
    assert match
    parsed = json.loads(match.group(1))
    primary_image = _by_id(
        parsed,
        "https://brodewata.com/transportation#primaryimage",
    )
    assert primary_image["url"] == "https://brodewata.com/hero.webp"


def test_transportation_structured_data_route_has_priority():
    routes = [
        route
        for route in admin_products.router.routes
        if getattr(route, "path", None) == "/transportation"
        and "GET" in (getattr(route, "methods", set()) or set())
    ]

    assert routes
    assert routes[0].endpoint.__name__ == "transportation_structured_data_patch"
