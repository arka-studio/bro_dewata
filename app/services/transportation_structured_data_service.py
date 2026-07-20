from __future__ import annotations

import json
from typing import Any
from urllib.parse import urljoin

from app.core.config import settings
from app.core.public_site_config import PUBLIC_SITE_CONFIG

_LOGO_PATH = "/static/uploads/logos/LOGO%20VERTIKAL.webp"
_TRANSPORTATION_PATH = "/transportation"
_TRANSPORT_SERVICES: tuple[tuple[str, str, str], ...] = (
    (
        "Bali Airport Transfer",
        "/transportation/airport-transfer",
        "Private airport pickup and drop-off service between Ngurah Rai Airport and destinations across Bali.",
    ),
    (
        "Private Bali Drop Off",
        "/transportation/private-drop-off",
        "Private point-to-point transportation in Bali with route, passenger, luggage, and optional stop planning.",
    ),
    (
        "Bali Car Rental",
        "/transportation/rental",
        "Car rental options for Bali trips, including vehicle selection based on passenger and luggage requirements.",
    ),
)


def _base_url(value: str | None = None) -> str:
    return str(value or settings.BASE_URL or "https://brodewata.com").strip().rstrip("/")


def _absolute_url(value: str | None, base_url: str) -> str | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    if raw.startswith(("http://", "https://")):
        return raw
    return urljoin(base_url.rstrip("/") + "/", raw.lstrip("/"))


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


def build_transportation_structured_data(
    *,
    title: str,
    description: str,
    hero_image: str | None = None,
    base_url: str | None = None,
) -> str:
    """Return safe JSON-LD for the transportation landing page."""
    base = _base_url(base_url)
    home_url = f"{base}/"
    page_url = f"{base}{_TRANSPORTATION_PATH}"
    organization_id = f"{home_url}#organization"
    website_id = f"{home_url}#website"
    logo_id = f"{home_url}#logo"
    webpage_id = f"{page_url}#webpage"
    service_id = f"{page_url}#service"
    services_id = f"{page_url}#services"
    breadcrumb_id = f"{page_url}#breadcrumb"
    primary_image_id = f"{page_url}#primaryimage"
    logo_url = _absolute_url(_LOGO_PATH, base)
    hero_url = _absolute_url(hero_image, base)
    phone = _international_phone()

    organization: dict[str, Any] = {
        "@type": "TravelAgency",
        "@id": organization_id,
        "name": PUBLIC_SITE_CONFIG.brand_name,
        "legalName": PUBLIC_SITE_CONFIG.legal_company_name,
        "url": home_url,
        "description": (
            "Bro Dewata provides private transportation, airport transfers, "
            "car rental, curated travel packages, and local Bali support."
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

    item_list_elements: list[dict[str, Any]] = []
    offer_catalog_items: list[dict[str, Any]] = []
    for position, (name, path, service_description) in enumerate(_TRANSPORT_SERVICES, start=1):
        url = f"{base}{path}"
        service = {
            "@type": "Service",
            "name": name,
            "url": url,
            "description": service_description,
            "provider": {"@id": organization_id},
            "areaServed": {"@type": "AdministrativeArea", "name": "Bali"},
        }
        item_list_elements.append(
            {
                "@type": "ListItem",
                "position": position,
                "name": name,
                "url": url,
                "item": service,
            }
        )
        offer_catalog_items.append(
            {
                "@type": "Offer",
                "itemOffered": service,
            }
        )

    transportation_service: dict[str, Any] = {
        "@type": "Service",
        "@id": service_id,
        "name": "Bro Dewata Bali Transportation Services",
        "url": page_url,
        "description": description,
        "serviceType": (
            "Private Bali transportation, airport transfer, private drop-off, and car rental"
        ),
        "provider": {"@id": organization_id},
        "areaServed": {"@type": "AdministrativeArea", "name": "Bali"},
        "hasOfferCatalog": {
            "@type": "OfferCatalog",
            "name": "Bali Transportation Services",
            "itemListElement": offer_catalog_items,
        },
    }
    if hero_url:
        transportation_service["image"] = {"@id": primary_image_id}

    webpage: dict[str, Any] = {
        "@type": "WebPage",
        "@id": webpage_id,
        "url": page_url,
        "name": title,
        "description": description,
        "isPartOf": {"@id": website_id},
        "about": {"@id": service_id},
        "mainEntity": {"@id": service_id},
        "publisher": {"@id": organization_id},
        "breadcrumb": {"@id": breadcrumb_id},
        "hasPart": {"@id": services_id},
        "inLanguage": "en",
    }
    if hero_url:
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
        transportation_service,
        {
            "@type": "ItemList",
            "@id": services_id,
            "name": "Bro Dewata transportation services",
            "numberOfItems": len(item_list_elements),
            "itemListElement": item_list_elements,
        },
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
                    "name": "Transportation",
                    "item": page_url,
                },
            ],
        },
    ]

    if hero_url:
        graph.insert(
            1,
            {
                "@type": "ImageObject",
                "@id": primary_image_id,
                "url": hero_url,
                "contentUrl": hero_url,
                "caption": "Bro Dewata private Bali transportation service",
            },
        )

    return _safe_json_for_script(
        {
            "@context": "https://schema.org",
            "@graph": graph,
        }
    )
