from __future__ import annotations

import json
from typing import Any
from urllib.parse import urljoin

from app.core.config import settings
from app.core.public_site_config import PUBLIC_SITE_CONFIG

_LOGO_PATH = "/static/uploads/logos/LOGO%20VERTIKAL.webp"


def _base_url(value: str | None = None) -> str:
    return str(value or settings.BASE_URL or "https://brodewata.com").strip().rstrip("/")


def _absolute_url(value: str | None, base_url: str) -> str | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    if raw.startswith(("http://", "https://")):
        return raw
    return urljoin(base_url.rstrip("/") + "/", raw.lstrip("/"))


def _clean_text(value: Any) -> str:
    return " ".join(str(value or "").split()).strip()


def _international_phone() -> str:
    digits = "".join(char for char in PUBLIC_SITE_CONFIG.whatsapp_number if char.isdigit())
    return f"+{digits}" if digits else ""


def _safe_json_for_script(payload: dict[str, Any]) -> str:
    return (
        json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        .replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
    )


def _destination_list_item(
    destination: dict[str, Any],
    *,
    position: int,
    base_url: str,
) -> dict[str, Any] | None:
    name = _clean_text(destination.get("name"))
    url = _absolute_url(destination.get("href"), base_url)
    if not name or not url:
        return None

    place: dict[str, Any] = {
        "@type": "Place",
        "@id": f"{url}#place",
        "url": url,
        "name": name,
        "containedInPlace": {
            "@type": "AdministrativeArea",
            "name": "Bali",
        },
    }

    description = _clean_text(destination.get("description"))
    if description:
        place["description"] = description

    image_url = _absolute_url(destination.get("image"), base_url)
    if image_url:
        place["image"] = image_url

    location = _clean_text(destination.get("location"))
    if location:
        place["address"] = location

    return {
        "@type": "ListItem",
        "position": position,
        "item": place,
    }


def _faq_entity(page_url: str, category_label: str) -> dict[str, Any]:
    category = _clean_text(category_label) or "destination"
    return {
        "@type": "FAQPage",
        "@id": f"{page_url}#faq",
        "mainEntity": [
            {
                "@type": "Question",
                "name": "What can I find in this category?",
                "acceptedAnswer": {
                    "@type": "Answer",
                    "text": (
                        "This category includes carefully selected destinations, spots, "
                        f"and experiences matching the {category} theme, allowing you to "
                        "easily find places that match your interests."
                    ),
                },
            },
            {
                "@type": "Question",
                "name": "Are these places suitable for a day trip?",
                "acceptedAnswer": {
                    "@type": "Answer",
                    "text": (
                        "Yes, most of these destinations can be seamlessly integrated into "
                        "a half-day or full-day itinerary. We recommend allocating a few "
                        "hours for each to fully enjoy the experience."
                    ),
                },
            },
            {
                "@type": "Question",
                "name": "Can I combine these destinations with a private tour?",
                "acceptedAnswer": {
                    "@type": "Answer",
                    "text": (
                        "Absolutely. You can explore our packages or contact us via WhatsApp, "
                        "and our local experts will help you organize transport and build an "
                        "optimized route including these spots."
                    ),
                },
            },
        ],
    }


def build_destination_category_structured_data(
    *,
    category_slug: str,
    category_label: str,
    title: str,
    description: str,
    destinations: list[dict[str, Any]] | None = None,
    primary_image: str | None = None,
    base_url: str | None = None,
) -> str:
    """Return safe JSON-LD for a public destination category landing page."""
    base = _base_url(base_url)
    clean_slug = _clean_text(category_slug).strip("/") or "all"
    clean_label = _clean_text(category_label) or "Destinations"

    home_url = f"{base}/"
    explore_url = f"{base}/explore-experience"
    page_url = f"{base}/destinations/{clean_slug}"

    organization_id = f"{home_url}#organization"
    website_id = f"{home_url}#website"
    logo_id = f"{home_url}#logo"
    webpage_id = f"{page_url}#webpage"
    item_list_id = f"{page_url}#destination-list"
    breadcrumb_id = f"{page_url}#breadcrumb"
    faq_id = f"{page_url}#faq"
    primary_image_id = f"{page_url}#primaryimage"

    logo_url = _absolute_url(_LOGO_PATH, base)
    image_url = _absolute_url(primary_image, base)
    phone = _international_phone()

    organization: dict[str, Any] = {
        "@type": "TravelAgency",
        "@id": organization_id,
        "name": PUBLIC_SITE_CONFIG.brand_name,
        "legalName": PUBLIC_SITE_CONFIG.legal_company_name,
        "url": home_url,
        "description": (
            "Bro Dewata provides Bali destination discovery, private transportation, "
            "custom itineraries, curated travel packages, and local trip support."
        ),
        "logo": {"@id": logo_id},
        "image": {"@id": logo_id},
        "email": PUBLIC_SITE_CONFIG.email,
        "address": {
            "@type": "PostalAddress",
            "streetAddress": PUBLIC_SITE_CONFIG.address_line_1,
            "addressLocality": "Denpasar",
            "addressRegion": "Bali",
            "postalCode": "80221",
            "addressCountry": "ID",
        },
        "areaServed": {"@type": "AdministrativeArea", "name": "Bali"},
        "currenciesAccepted": "IDR",
    }
    if phone:
        organization["telephone"] = phone
        organization["contactPoint"] = {
            "@type": "ContactPoint",
            "telephone": phone,
            "contactType": "customer support",
            "areaServed": "ID",
            "availableLanguage": ["English", "Indonesian"],
        }

    destination_items = [
        item
        for position, destination in enumerate(destinations or [], start=1)
        if (
            item := _destination_list_item(
                destination,
                position=position,
                base_url=base,
            )
        )
    ]

    item_list: dict[str, Any] = {
        "@type": "ItemList",
        "@id": item_list_id,
        "name": f"{clean_label} destinations in Bali",
        "description": f"Curated {clean_label.lower()} destinations and experiences in Bali.",
        "numberOfItems": len(destination_items),
        "itemListOrder": "https://schema.org/ItemListOrderAscending",
        "itemListElement": destination_items,
    }

    faq = _faq_entity(page_url, clean_label)

    webpage: dict[str, Any] = {
        "@type": "CollectionPage",
        "@id": webpage_id,
        "url": page_url,
        "name": title,
        "description": description,
        "isPartOf": {"@id": website_id},
        "publisher": {"@id": organization_id},
        "breadcrumb": {"@id": breadcrumb_id},
        "mainEntity": {"@id": item_list_id},
        "hasPart": [
            {"@id": item_list_id},
            {"@id": faq_id},
        ],
        "about": {
            "@type": "Thing",
            "name": f"{clean_label} destinations in Bali",
        },
        "inLanguage": "en",
    }
    if image_url:
        webpage["primaryImageOfPage"] = {"@id": primary_image_id}
        webpage["image"] = {"@id": primary_image_id}

    graph: list[dict[str, Any]] = [
        {
            "@type": "ImageObject",
            "@id": logo_id,
            "url": logo_url,
            "contentUrl": logo_url,
            "caption": f"{PUBLIC_SITE_CONFIG.brand_name} logo",
        },
        organization,
        {
            "@type": "WebSite",
            "@id": website_id,
            "url": home_url,
            "name": PUBLIC_SITE_CONFIG.brand_name,
            "publisher": {"@id": organization_id},
            "inLanguage": "en",
        },
        webpage,
        item_list,
        faq,
        {
            "@type": "BreadcrumbList",
            "@id": breadcrumb_id,
            "itemListElement": [
                {
                    "@type": "ListItem",
                    "position": 1,
                    "name": "Home",
                    "item": home_url,
                },
                {
                    "@type": "ListItem",
                    "position": 2,
                    "name": "Explore Experiences",
                    "item": explore_url,
                },
                {
                    "@type": "ListItem",
                    "position": 3,
                    "name": f"{clean_label} Destinations",
                    "item": page_url,
                },
            ],
        },
    ]

    if image_url:
        graph.insert(
            1,
            {
                "@type": "ImageObject",
                "@id": primary_image_id,
                "url": image_url,
                "contentUrl": image_url,
                "caption": f"{clean_label} destinations in Bali",
            },
        )

    return _safe_json_for_script({"@context": "https://schema.org", "@graph": graph})
