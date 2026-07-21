from __future__ import annotations

import json
import re
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape


_TEMPLATE_ROOT = Path("app/templates")
_TEMPLATE_PATH = _TEMPLATE_ROOT / "public/category_progressive.html"
_PARTIAL_PATH = _TEMPLATE_ROOT / "public/partials/_destination_category_json_ld.html"
_INCLUDE = '{% include "public/partials/_destination_category_json_ld.html" %}'
_SCRIPT_RE = re.compile(
    r'<script id="destination-category-json-ld" type="application/ld\+json">(.*?)</script>',
    flags=re.DOTALL,
)


def _environment() -> Environment:
    environment = Environment(
        loader=FileSystemLoader(str(_TEMPLATE_ROOT)),
        autoescape=select_autoescape(["html", "xml"]),
    )
    environment.globals["BASE_URL"] = "https://brodewata.com"
    return environment


def _context(**overrides) -> dict:
    context = {
        "title": "Explore Bali Destinations | Bro Dewata",
        "description": "Discover food destinations in Bali with Bro Dewata.",
        "hero_title": "Explore Bali Destinations",
        "hero_subtitle": "Discover curated destinations and experiences across Bali.",
        "category_slug": "food",
        "category_label": "Food",
    }
    context.update(overrides)
    return context


def _render(**overrides) -> str:
    return _environment().get_template("public/category_progressive.html").render(
        **_context(**overrides)
    )


def _payload(html: str) -> dict:
    match = _SCRIPT_RE.search(html)
    assert match
    return json.loads(match.group(1))


def _by_id(payload: dict, entity_id: str) -> dict:
    return next(entity for entity in payload["@graph"] if entity.get("@id") == entity_id)


def test_destination_category_partial_is_in_head_once_and_route_code_is_untouched():
    source = _TEMPLATE_PATH.read_text(encoding="utf-8")

    assert source.count(_INCLUDE) == 1
    assert source.index(_INCLUDE) < source.index("</head>")
    assert _PARTIAL_PATH.exists()

    route_source = Path(
        "app/routes/public_destinations_progressive_patch.py"
    ).read_text(encoding="utf-8")
    assert "destination-category-json-ld" not in route_source
    assert "_destination_category_json_ld" not in route_source


def test_destination_category_json_ld_uses_core_page_business_faq_and_breadcrumb_entities():
    payload = _payload(_render())
    page_url = "https://brodewata.com/destinations/food"

    organization = _by_id(payload, "https://brodewata.com/#organization")
    logo = _by_id(payload, "https://brodewata.com/#logo")
    website = _by_id(payload, "https://brodewata.com/#website")
    webpage = _by_id(payload, f"{page_url}#webpage")
    faq = _by_id(payload, f"{page_url}#faq")
    breadcrumb = _by_id(payload, f"{page_url}#breadcrumb")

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
    assert logo["url"] == (
        "https://brodewata.com/static/uploads/logos/LOGO%20VERTIKAL.webp"
    )

    assert website["publisher"] == {"@id": organization["@id"]}
    assert webpage["@type"] == "CollectionPage"
    assert webpage["url"] == page_url
    assert webpage["isPartOf"] == {"@id": website["@id"]}
    assert webpage["publisher"] == {"@id": organization["@id"]}
    assert webpage["breadcrumb"] == {"@id": breadcrumb["@id"]}
    assert webpage["hasPart"] == {"@id": faq["@id"]}
    assert webpage["about"]["name"] == "Food destinations in Bali"

    assert faq["@type"] == "FAQPage"
    assert [question["name"] for question in faq["mainEntity"]] == [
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


def test_destination_category_stage_one_has_no_destination_product_or_rating_entities():
    payload = _payload(_render())
    serialized = json.dumps(payload)

    for disallowed in [
        '"ItemList"',
        '"Place"',
        '"Product"',
        '"Offer"',
        '"TouristTrip"',
        '"AggregateRating"',
        '"Review"',
    ]:
        assert disallowed not in serialized

    assert "ratingValue" not in serialized
    assert "reviewCount" not in serialized


def test_destination_category_json_ld_is_safe_inside_script_element():
    html = _render(
        title="Food </script><script>alert(1)</script>",
        description="Food & destinations <collection>",
        category_label="Food & Dining",
    )

    assert html.count('id="destination-category-json-ld"') == 1
    match = _SCRIPT_RE.search(html)
    assert match
    encoded = match.group(1)
    assert "</script><script>alert(1)</script>" not in encoded
    assert "<collection>" not in encoded
    assert "\\u003c/script\\u003e" in encoded
    assert "\\u0026" in encoded

    payload = json.loads(encoded)
    webpage = _by_id(payload, "https://brodewata.com/destinations/food#webpage")
    assert webpage["name"] == "Food </script><script>alert(1)</script>"
    assert webpage["description"] == "Food & destinations <collection>"


def test_destination_category_include_does_not_change_rendered_body():
    source = _TEMPLATE_PATH.read_text(encoding="utf-8")
    baseline_source = source.replace(f"{_INCLUDE}\n", "", 1)
    environment = _environment()

    rendered = environment.get_template("public/category_progressive.html").render(
        **_context()
    )
    baseline = environment.from_string(baseline_source).render(**_context())

    assert rendered.split("</head>", 1)[1] == baseline.split("</head>", 1)[1]
    assert "initial-skeleton" in rendered
    assert "loadNextBatch" in rendered
    assert "/destinations/${CATEGORY_SLUG}/data" in rendered


def test_destination_category_entity_changes_by_category_without_query_parameters():
    payload = _payload(
        _render(
            category_slug="cafe",
            category_label="Cafe",
            title="Cafe Destinations in Bali | Bro Dewata",
        )
    )
    page_url = "https://brodewata.com/destinations/cafe"
    webpage = _by_id(payload, f"{page_url}#webpage")
    breadcrumb = _by_id(payload, f"{page_url}#breadcrumb")

    assert webpage["url"] == page_url
    assert "?" not in webpage["url"]
    assert webpage["about"]["name"] == "Cafe destinations in Bali"
    assert breadcrumb["itemListElement"][-1] == {
        "@type": "ListItem",
        "position": 3,
        "name": "Cafe Destinations",
        "item": page_url,
    }
