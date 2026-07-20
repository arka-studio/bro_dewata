from __future__ import annotations

import json
from typing import Any
from urllib.parse import urljoin

from app.core.config import settings
from app.core.public_site_config import PUBLIC_SITE_CONFIG

_LOGO_PATH = "/static/uploads/logos/LOGO%20VERTIKAL.webp"
_AIRPORT_TRANSFER_PATH = "/transportation/airport-transfer"
_AIRPORT_NAME = "I Gusti Ngurah Rai International Airport"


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


def _transfer_offer(
    *,
    name: str,
    description: str,
    page_url: str,
    organization_id: str,
    airport_id: str,
) -> dict[str, Any]:
    return {
        "@type": "Offer",
        "url": f"{page_url}#booking-widget",
        "seller": {"@id": organization_id},
        "itemOffered": {
            "@type": "Service",
            "name": name,
            "description": description,
            "provider": {"@id": organization_id},
            "areaServed": {"@type": "AdministrativeArea", "name": "Bali"},
            "serviceType": name,
            "mentions": {"@id": airport_id},
        },
    }


def build_airport_transfer_structured_data(
    *,
    title: str,
    description: str,
    hero_image: str | None = None,
    base_url: str | None = None,
) -> str:
    """Return safe JSON-LD for the public Bali airport transfer landing page."""
    base = _base_url(base_url)
    home_url = f"{base}/"
    transportation_url = f"{base}/transportation"
    page_url = f"{base}{_AIRPORT_TRANSFER_PATH}"

    organization_id = f"{home_url}#organization"
    website_id = f"{home_url}#website"
    logo_id = f"{home_url}#logo"
    webpage_id = f"{page_url}#webpage"
    service_id = f"{page_url}#service"
    airport_id = f"{page_url}#airport-dps"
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

    service: dict[str, Any] = {
        "@type": "Service",
        "@id": service_id,
        "name": "Bro Dewata Bali Airport Transfer",
        "url": page_url,
        "description": description,
        "serviceType": "Private Bali airport transfer",
        "provider": {"@id": organization_id},
        "areaServed": {"@type": "AdministrativeArea", "name": "Bali"},
        "mentions": {"@id": airport_id},
        "hasOfferCatalog": {
            "@type": "OfferCatalog",
            "name": "Bali Airport Transfer Options",
            "itemListElement": [
                _transfer_offer(
                    name="Bali Airport Arrival Transfer",
                    description=(
                        "Private pickup from I Gusti Ngurah Rai International Airport "
                        "to a selected destination in Bali."
                    ),
                    page_url=page_url,
                    organization_id=organization_id,
                    airport_id=airport_id,
                ),
                _transfer_offer(
                    name="Bali Airport Departure Transfer",
                    description=(
                        "Private pickup from a selected Bali location to I Gusti "
                        "Ngurah Rai International Airport."
                    ),
                    page_url=page_url,
                    organization_id=organization_id,
                    airport_id=airport_id,
                ),
            ],
        },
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
        {
            "@type": "Airport",
            "@id": airport_id,
            "name": _AIRPORT_NAME,
            "alternateName": ["Ngurah Rai International Airport", "DPS Airport"],
            "identifier": "DPS",
            "containedInPlace": {"@type": "AdministrativeArea", "name": "Bali"},
        },
        service,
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
                    "name": "Airport Transfer",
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
                "caption": "Private airport pickup and drop-off service in Bali",
            },
        )

    return _safe_json_for_script(
        {
            "@context": "https://schema.org",
            "@graph": graph,
        }
    )
