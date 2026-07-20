from __future__ import annotations

import json
import re

from app.routes import admin_packages
from app.routes import public_home_structured_data_patch as homepage_patch
from app.services.public_structured_data_service import build_homepage_structured_data


def _payload(**overrides):
    json_ld = build_homepage_structured_data(
        title=overrides.get("title", "Bro Dewata - Bali Travel"),
        description=overrides.get("description", "Bali travel services."),
        hero_image=overrides.get("hero_image", "/static/uploads/hero.webp"),
        base_url=overrides.get("base_url", "https://brodewata.com"),
    )
    return json.loads(json_ld)


def _by_id(payload: dict, entity_id: str) -> dict:
    return next(item for item in payload["@graph"] if item.get("@id") == entity_id)


def test_homepage_organization_uses_verified_footer_identity_and_navbar_logo():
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


def test_homepage_graph_connects_webpage_website_business_and_breadcrumb():
    payload = _payload()
    webpage = _by_id(payload, "https://brodewata.com/#webpage")
    website = _by_id(payload, "https://brodewata.com/#website")
    breadcrumb = _by_id(payload, "https://brodewata.com/#breadcrumb")

    assert webpage["@type"] == "WebPage"
    assert webpage["isPartOf"] == {"@id": "https://brodewata.com/#website"}
    assert webpage["about"] == {"@id": "https://brodewata.com/#organization"}
    assert webpage["publisher"] == {"@id": "https://brodewata.com/#organization"}
    assert webpage["breadcrumb"] == {"@id": "https://brodewata.com/#breadcrumb"}
    assert webpage["primaryImageOfPage"] == {
        "@id": "https://brodewata.com/#primaryimage"
    }
    assert website["publisher"] == {"@id": "https://brodewata.com/#organization"}
    assert breadcrumb["itemListElement"][0]["item"] == "https://brodewata.com/"


def test_homepage_json_ld_is_safe_inside_script_element():
    json_ld = build_homepage_structured_data(
        title="Travel </script><script>alert(1)</script>",
        description="Bali & Lombok <travel>",
        base_url="https://brodewata.com",
    )

    assert "</script>" not in json_ld
    assert "<travel>" not in json_ld
    assert "\u003c/script\u003e" in json_ld
    parsed = json.loads(json_ld)
    webpage = _by_id(parsed, "https://brodewata.com/#webpage")
    assert webpage["name"] == "Travel </script><script>alert(1)</script>"


def test_response_patch_changes_only_json_ld_in_head():
    original = """<!doctype html><html><head>
<meta property="og:image" content="https://cdn.brodewata.com/hero.webp">
<script type="application/ld+json">{"old":true}</script>
<style>body{margin:0}</style></head><body><main>Visual content</main></body></html>"""

    updated = homepage_patch.replace_homepage_json_ld(original)

    assert updated.split("</head>", 1)[1] == original.split("</head>", 1)[1]
    assert updated.count('type="application/ld+json"') == 1
    assert updated.count('id="homepage-json-ld"') == 1
    assert '{"old":true}' not in updated
    assert "https://cdn.brodewata.com/hero.webp" in updated

    match = re.search(
        r'<script id="homepage-json-ld" type="application/ld\+json">(.*?)</script>',
        updated,
        flags=re.DOTALL,
    )
    assert match
    json.loads(match.group(1))


def test_response_patch_inserts_escaped_json_sequences_literally():
    original = """<!doctype html><html><head>
<meta property="og:image" content="https://cdn.brodewata.com/hero.webp?width=1200&amp;format=webp">
<script type="application/ld+json">{"old":true}</script>
</head><body><main>Visual content</main></body></html>"""

    updated = homepage_patch.replace_homepage_json_ld(original)

    assert 'id="homepage-json-ld"' in updated
    assert "\\u0026" in updated
    assert updated.split("</head>", 1)[1] == original.split("</head>", 1)[1]

    match = re.search(
        r'<script id="homepage-json-ld" type="application/ld\+json">(.*?)</script>',
        updated,
        flags=re.DOTALL,
    )
    assert match
    payload = json.loads(match.group(1))
    primary_image = _by_id(payload, "https://brodewata.com/#primaryimage")
    assert primary_image["url"].endswith("?width=1200&format=webp")


def test_homepage_structured_data_route_has_priority():
    home_routes = [
        route
        for route in admin_packages.router.routes
        if getattr(route, "path", None) == "/"
        and "GET" in (getattr(route, "methods", set()) or set())
    ]

    assert home_routes
    assert home_routes[0].endpoint.__name__ == "homepage_structured_data_patch"
