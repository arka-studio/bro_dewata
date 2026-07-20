from __future__ import annotations

import json
from typing import Any
from urllib.parse import urljoin

from app.core.config import settings
from app.core.public_site_config import PUBLIC_SITE_CONFIG

_LOGO_PATH = "/static/uploads/logos/LOGO%20VERTIKAL.webp"
_CUSTOM_PACKAGE_PATH = "/packages/custom"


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


def _clean_text(value: Any) -> str:
    return " ".join(str(value or "").split()).strip()


def _number(value: Any) -> float | None:
    try:
        if value in (None, ""):
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _safe_json_for_script(payload: dict[str, Any]) -> str:
    return (
        json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        .replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
    )


def _destination_item(
    destination: dict[str, Any],
    *,
    position: int,
    base_url: str,
) -> dict[str, Any] | None:
    name = _clean_text(destination.get("name"))
    if not name:
        return None

    place: dict[str, Any] = {
        "@type": "Place",
        "name": name,
    }

    detail_url = _absolute_url(destination.get("url"), base_url)
    if detail_url:
        place["url"] = detail_url

    image_url = _absolute_url(destination.get("image"), base_url)
    if image_url:
        place["image"] = image_url

    category = _clean_text(destination.get("category"))
    region = _clean_text(destination.get("region"))
    description_parts = [part for part in [category, region] if part]
    if description_parts:
        place["description"] = " destination in ".join(description_parts)
    if region:
        place["address"] = region

    return {
        "@type": "ListItem",
        "position": position,
        "item": place,
    }


def _tier_offer(
    tier: dict[str, Any],
    *,
    page_url: str,
    base_url: str,
    organization_id: str,
    position: int,
) -> dict[str, Any] | None:
    label = _clean_text(tier.get("label"))
    if not label:
        return None

    tier_id = _clean_text(tier.get("id")) or str(position)
    offered_service: dict[str, Any] = {
        "@type": "Service",
        "@id": f"{page_url}#transport-{tier_id}",
        "name": f"{label} private transport for a custom Bali itinerary",
        "serviceType": "Private Bali transport tier for a custom itinerary",
        "provider": {"@id": organization_id},
        "areaServed": {"@type": "AdministrativeArea", "name": "Bali"},
    }

    description = _clean_text(tier.get("description"))
    if description:
        offered_service["description"] = description

    image_url = _absolute_url(tier.get("image"), base_url)
    if image_url:
        offered_service["image"] = image_url

    offer: dict[str, Any] = {
        "@type": "Offer",
        "@id": f"{page_url}#transport-offer-{tier_id}",
        "url": f"{page_url}#tier-list",
        "name": f"{label} custom package transport",
        "seller": {"@id": organization_id},
        "itemOffered": offered_service,
    }

    price = _number(tier.get("price_10h"))
    if price is not None and price > 0:
        formatted_price = f"{price:.2f}"
        offer["price"] = formatted_price
        offer["priceCurrency"] = "IDR"
        offer["priceSpecification"] = {
            "@type": "UnitPriceSpecification",
            "price": formatted_price,
            "priceCurrency": "IDR",
            "referenceQuantity": {
                "@type": "QuantitativeValue",
                "value": 10,
                "unitCode": "HUR",
                "unitText": "hour",
            },
        }

    return offer


def build_custom_package_structured_data(
    *,
    title: str,
    description: str,
    destinations: list[dict[str, Any]] | None = None,
    tiers: list[dict[str, Any]] | None = None,
    hero_image: str | None = None,
    base_url: str | None = None,
) -> str:
    """Return safe JSON-LD for the public custom Bali package builder."""
    base = _base_url(base_url)
    home_url = f"{base}/"
    packages_url = f"{base}/packages"
    page_url = f"{base}{_CUSTOM_PACKAGE_PATH}"

    organization_id = f"{home_url}#organization"
    website_id = f"{home_url}#website"
    logo_id = f"{home_url}#logo"
    webpage_id = f"{page_url}#webpage"
    service_id = f"{page_url}#service"
    catalog_id = f"{page_url}#transport-catalog"
    destinations_id = f"{page_url}#destination-options"
    howto_id = f"{page_url}#howto"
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
            "Bro Dewata provides private Bali transportation, custom itinerary "
            "planning, curated travel packages, and local trip support."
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
            item := _destination_item(
                destination,
                position=position,
                base_url=base,
            )
        )
    ]
    destination_list: dict[str, Any] = {
        "@type": "ItemList",
        "@id": destinations_id,
        "name": "Destination options shown in the custom Bali package builder",
        "numberOfItems": len(destination_items),
        "itemListOrder": "https://schema.org/ItemListOrderAscending",
        "itemListElement": destination_items,
    }

    tier_offers = [
        offer
        for position, tier in enumerate(tiers or [], start=1)
        if (
            offer := _tier_offer(
                tier,
                page_url=page_url,
                base_url=base,
                organization_id=organization_id,
                position=position,
            )
        )
    ]
    transport_catalog: dict[str, Any] = {
        "@type": "OfferCatalog",
        "@id": catalog_id,
        "name": "Private transport options for a custom Bali package",
        "numberOfItems": len(tier_offers),
        "itemListOrder": "https://schema.org/ItemListOrderAscending",
        "itemListElement": tier_offers,
    }

    service: dict[str, Any] = {
        "@type": "Service",
        "@id": service_id,
        "name": "Bro Dewata Custom Bali Package Planning",
        "url": page_url,
        "description": description,
        "serviceType": "Custom Bali itinerary and private tour planning",
        "category": "Custom travel planning",
        "provider": {"@id": organization_id},
        "areaServed": {"@type": "AdministrativeArea", "name": "Bali"},
        "hasOfferCatalog": {"@id": catalog_id},
    }
    if hero_url:
        service["image"] = {"@id": primary_image_id}

    howto: dict[str, Any] = {
        "@type": "HowTo",
        "@id": howto_id,
        "name": "How to build a custom Bali package with Bro Dewata",
        "description": (
            "Choose trip details, destinations, travel pace, and private transport, "
            "then review the route estimate before requesting confirmation."
        ),
        "step": [
            {
                "@type": "HowToStep",
                "position": 1,
                "name": "Enter trip details",
                "text": "Choose the travel date, start time, pickup, drop-off, and group size.",
                "url": f"{page_url}#trip-details",
            },
            {
                "@type": "HowToStep",
                "position": 2,
                "name": "Choose destinations",
                "text": "Add suitable Bali destinations to the custom route.",
                "url": f"{page_url}#destination-list",
            },
            {
                "@type": "HowToStep",
                "position": 3,
                "name": "Review the route estimate",
                "text": "Review route timing, estimated duration, and available ticket data.",
                "url": f"{page_url}#map",
            },
            {
                "@type": "HowToStep",
                "position": 4,
                "name": "Choose private transport",
                "text": "Select a vehicle tier that fits the planned group and route.",
                "url": f"{page_url}#tier-list",
            },
            {
                "@type": "HowToStep",
                "position": 5,
                "name": "Request package confirmation",
                "text": "Send the custom package request to Bro Dewata for final confirmation.",
                "url": f"{page_url}#review",
            },
        ],
    }

    webpage: dict[str, Any] = {
        "@type": "WebPage",
        "@id": webpage_id,
        "url": page_url,
        "name": title,
        "description": description,
        "isPartOf": {"@id": website_id},
        "about": {"@id": service_id},
        "mainEntity": {"@id": service_id},
        "hasPart": [
            {"@id": catalog_id},
            {"@id": destinations_id},
            {"@id": howto_id},
        ],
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
        transport_catalog,
        destination_list,
        howto,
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
                    "name": "Packages",
                    "item": packages_url,
                },
                {
                    "@type": "ListItem",
                    "position": 3,
                    "name": "Custom Package",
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
                "caption": "Private transport option for a custom Bali itinerary",
            },
        )

    return _safe_json_for_script(
        {
            "@context": "https://schema.org",
            "@graph": graph,
        }
    )
