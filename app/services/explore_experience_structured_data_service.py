from __future__ import annotations

import json
from typing import Any
from urllib.parse import urljoin

from app.core.config import settings
from app.core.public_site_config import PUBLIC_SITE_CONFIG

_LOGO_PATH = "/static/uploads/logos/LOGO%20VERTIKAL.webp"
_EXPLORE_PATH = "/explore-experience"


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


def _category_list_item(
    category: dict[str, Any],
    *,
    position: int,
    base_url: str,
    website_id: str,
) -> dict[str, Any] | None:
    name = _clean_text(category.get("category_name"))
    href = _absolute_url(category.get("href"), base_url)
    if not name or not href:
        return None

    category_page: dict[str, Any] = {
        "@type": "CollectionPage",
        "@id": f"{href}#collection",
        "url": href,
        "name": f"{name} Experiences in Bali",
        "description": f"Explore {name} destinations and travel experiences in Bali.",
        "isPartOf": {"@id": website_id},
        "about": {"@type": "Thing", "name": name},
        "inLanguage": "en",
    }

    image_url = _absolute_url(category.get("image"), base_url)
    if image_url:
        category_page["image"] = image_url

    return {
        "@type": "ListItem",
        "position": position,
        "item": category_page,
    }


def build_explore_experience_structured_data(
    *,
    title: str,
    description: str,
    categories: list[dict[str, Any]] | None = None,
    primary_image: str | None = None,
    base_url: str | None = None,
) -> str:
    """Return safe JSON-LD for the Explore Experience category hub."""
    base = _base_url(base_url)
    home_url = f"{base}/"
    page_url = f"{base}{_EXPLORE_PATH}"

    organization_id = f"{home_url}#organization"
    website_id = f"{home_url}#website"
    logo_id = f"{home_url}#logo"
    webpage_id = f"{page_url}#webpage"
    category_list_id = f"{page_url}#category-list"
    breadcrumb_id = f"{page_url}#breadcrumb"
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

    category_items = [
        item
        for position, category in enumerate(categories or [], start=1)
        if (
            item := _category_list_item(
                category,
                position=position,
                base_url=base,
                website_id=website_id,
            )
        )
    ]

    category_list: dict[str, Any] = {
        "@type": "ItemList",
        "@id": category_list_id,
        "name": "Bali Experience Categories",
        "description": "Curated categories for discovering Bali destinations and travel experiences.",
        "numberOfItems": len(category_items),
        "itemListOrder": "https://schema.org/ItemListUnordered",
        "itemListElement": category_items,
    }

    webpage: dict[str, Any] = {
        "@type": "CollectionPage",
        "@id": webpage_id,
        "url": page_url,
        "name": title,
        "description": description,
        "isPartOf": {"@id": website_id},
        "publisher": {"@id": organization_id},
        "breadcrumb": {"@id": breadcrumb_id},
        "mainEntity": {"@id": category_list_id},
        "hasPart": {"@id": category_list_id},
        "about": [
            {"@type": "Thing", "name": "Bali travel experiences"},
            {"@type": "Thing", "name": "Bali attractions"},
            {"@type": "Thing", "name": "Bali destinations"},
        ],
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
        category_list,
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
                "caption": "Bali travel experience categories curated by Bro Dewata",
            },
        )

    return _safe_json_for_script({"@context": "https://schema.org", "@graph": graph})
