from __future__ import annotations

import json
from typing import Any
from urllib.parse import urljoin

from app.core.config import settings
from app.core.public_site_config import PUBLIC_SITE_CONFIG

_LOGO_PATH = "/static/uploads/logos/LOGO%20VERTIKAL.webp"
_PRIVATE_DROP_OFF_PATH = "/transportation/private-drop-off"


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


def build_private_drop_off_structured_data(
    *,
    title: str,
    description: str,
    hero_image: str | None = None,
    base_url: str | None = None,
) -> str:
    """Return safe JSON-LD for the public private drop-off landing page."""
    base = _base_url(base_url)
    home_url = f"{base}/"
    transportation_url = f"{base}/transportation"
    page_url = f"{base}{_PRIVATE_DROP_OFF_PATH}"

    organization_id = f"{home_url}#organization"
    website_id = f"{home_url}#website"
    logo_id = f"{home_url}#logo"
    webpage_id = f"{page_url}#webpage"
    service_id = f"{page_url}#service"
    catalog_id = f"{page_url}#offers"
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
            "Bro Dewata provides private Bali transportation, airport transfers, "
            "car rental, curated travel packages, and local trip support."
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

    offered_service = {
        "@type": "Service",
        "name": "Private Point-to-Point Bali Transfer",
        "description": (
            "A private vehicle and local driver for a selected pickup and drop-off "
            "location in Bali, planned around passenger and luggage requirements."
        ),
        "serviceType": "Private point-to-point transportation in Bali",
        "provider": {"@id": organization_id},
        "areaServed": {"@type": "AdministrativeArea", "name": "Bali"},
    }

    offer_catalog: dict[str, Any] = {
        "@type": "OfferCatalog",
        "@id": catalog_id,
        "name": "Private Bali Drop-Off Service",
        "itemListElement": [
            {
                "@type": "Offer",
                "url": f"{page_url}#dropoff-widget",
                "seller": {"@id": organization_id},
                "itemOffered": offered_service,
            }
        ],
    }

    service: dict[str, Any] = {
        "@type": "Service",
        "@id": service_id,
        "name": "Bro Dewata Private Bali Drop-Off",
        "url": page_url,
        "description": description,
        "serviceType": "Private point-to-point transportation in Bali",
        "category": "Private ground transportation",
        "provider": {"@id": organization_id},
        "areaServed": {"@type": "AdministrativeArea", "name": "Bali"},
        "hasOfferCatalog": {"@id": catalog_id},
    }
    if hero_url:
        service["image"] = {"@id": primary_image_id}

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
        service,
        offer_catalog,
        webpage,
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
                    "item": transportation_url,
                },
                {
                    "@type": "ListItem",
                    "position": 3,
                    "name": "Private Drop Off",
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
                "caption": "Private point-to-point transportation service in Bali",
            },
        )

    return _safe_json_for_script(
        {
            "@context": "https://schema.org",
            "@graph": graph,
        }
    )
