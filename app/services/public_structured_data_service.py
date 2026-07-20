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


def build_homepage_structured_data(
    *,
    title: str,
    description: str,
    hero_image: str | None = None,
    base_url: str | None = None,
) -> str:
    """Return safe JSON-LD for the public homepage using published site identity."""
    base = _base_url(base_url)
    home_url = f"{base}/"
    organization_id = f"{home_url}#organization"
    website_id = f"{home_url}#website"
    webpage_id = f"{home_url}#webpage"
    breadcrumb_id = f"{home_url}#breadcrumb"
    logo_id = f"{home_url}#logo"
    logo_url = _absolute_url(_LOGO_PATH, base)
    hero_url = _absolute_url(hero_image, base)
    phone = _international_phone()

    organization: dict[str, Any] = {
        "@type": "TravelAgency",
        "@id": organization_id,
        "name": PUBLIC_SITE_CONFIG.brand_name,
        "legalName": PUBLIC_SITE_CONFIG.legal_company_name,
        "url": home_url,
        "description": description,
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
        "areaServed": {
            "@type": "AdministrativeArea",
            "name": "Bali",
        },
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
            "description": description,
            "publisher": {"@id": organization_id},
            "inLanguage": "en",
        },
        {
            "@type": "WebPage",
            "@id": webpage_id,
            "url": home_url,
            "name": title,
            "description": description,
            "isPartOf": {"@id": website_id},
            "about": {"@id": organization_id},
            "publisher": {"@id": organization_id},
            "breadcrumb": {"@id": breadcrumb_id},
            "inLanguage": "en",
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
                }
            ],
        },
    ]

    if hero_url:
        primary_image_id = f"{home_url}#primaryimage"
        graph.insert(
            1,
            {
                "@type": "ImageObject",
                "@id": primary_image_id,
                "url": hero_url,
                "contentUrl": hero_url,
                "caption": "Bro Dewata Bali travel experiences and destinations",
            },
        )
        for entity in graph:
            if entity.get("@id") == webpage_id:
                entity["primaryImageOfPage"] = {"@id": primary_image_id}
                entity["image"] = {"@id": primary_image_id}
                break

    return _safe_json_for_script(
        {
            "@context": "https://schema.org",
            "@graph": graph,
        }
    )
