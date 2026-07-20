from __future__ import annotations

import json
from typing import Any
from urllib.parse import urljoin

from app.core.config import settings
from app.core.public_site_config import PUBLIC_SITE_CONFIG

_LOGO_PATH = "/static/uploads/logos/LOGO%20VERTIKAL.webp"
_PACKAGES_PATH = "/packages"
_PACKAGES_TITLE = "Ready-Made Bali Packages | Bro Dewata"
_PACKAGES_DESCRIPTION = (
    "Browse ready-made Bali travel packages with curated destinations, "
    "private transport, and local WhatsApp support."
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


def _number(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _sort_order(value: Any) -> int:
    number = _number(value)
    if number is None or number < 0:
        return 9999
    return int(number)


def _safe_json_for_script(payload: dict[str, Any]) -> str:
    return (
        json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        .replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
    )


def _destination_place(destination: Any) -> dict[str, Any] | None:
    if isinstance(destination, str):
        name = destination.strip()
        if not name:
            return None
        return {"@type": "Place", "name": name}

    if not isinstance(destination, dict):
        return None

    name = str(
        destination.get("name")
        or destination.get("title")
        or destination.get("slug")
        or ""
    ).strip()
    if not name:
        return None

    place: dict[str, Any] = {"@type": "Place", "name": name}
    slug = str(destination.get("slug") or "").strip()
    if slug:
        place["identifier"] = slug

    coordinates = destination.get("coordinates")
    longitude = _number(coordinates[0]) if isinstance(coordinates, (list, tuple)) and len(coordinates) == 2 else None
    latitude = _number(coordinates[1]) if isinstance(coordinates, (list, tuple)) and len(coordinates) == 2 else None
    if longitude is not None and latitude is not None:
        place["geo"] = {
            "@type": "GeoCoordinates",
            "longitude": longitude,
            "latitude": latitude,
        }
    return place


def _package_itinerary(card: dict[str, Any]) -> dict[str, Any] | None:
    raw_destinations = card.get("destinations")
    destinations = raw_destinations if isinstance(raw_destinations, list) else []
    ordered = sorted(
        destinations,
        key=lambda item: _sort_order(item.get("sort_order"))
        if isinstance(item, dict)
        else 9999,
    )
    places = [place for item in ordered if (place := _destination_place(item))]
    if places:
        return {
            "@type": "ItemList",
            "name": f"{card.get('name') or 'Bali package'} itinerary",
            "numberOfItems": len(places),
            "itemListOrder": "https://schema.org/ItemListOrderAscending",
            "itemListElement": [
                {
                    "@type": "ListItem",
                    "position": position,
                    "item": place,
                }
                for position, place in enumerate(places, start=1)
            ],
        }

    area = str(card.get("area") or "").strip()
    if area:
        return {"@type": "Place", "name": area}
    return None


def build_packages_structured_data(
    cards: list[dict[str, Any]],
    *,
    base_url: str | None = None,
    title: str = _PACKAGES_TITLE,
    description: str = _PACKAGES_DESCRIPTION,
) -> str:
    """Return safe, complete JSON-LD for the public packages listing page."""
    base = _base_url(base_url)
    home_url = f"{base}/"
    page_url = f"{base}{_PACKAGES_PATH}"
    organization_id = f"{home_url}#organization"
    website_id = f"{home_url}#website"
    logo_id = f"{home_url}#logo"
    webpage_id = f"{page_url}#webpage"
    breadcrumb_id = f"{page_url}#breadcrumb"
    item_list_id = f"{page_url}#itemlist"
    primary_image_id = f"{page_url}#primaryimage"
    logo_url = _absolute_url(_LOGO_PATH, base)
    phone = _international_phone()

    organization: dict[str, Any] = {
        "@type": "TravelAgency",
        "@id": organization_id,
        "name": PUBLIC_SITE_CONFIG.brand_name,
        "legalName": PUBLIC_SITE_CONFIG.legal_company_name,
        "url": home_url,
        "description": (
            "Bro Dewata provides curated Bali travel packages, private "
            "transportation, airport transfers, and local trip support."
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

    list_items: list[dict[str, Any]] = []
    for position, card in enumerate(cards, start=1):
        package_url = _absolute_url(card.get("href"), base) or page_url
        trip: dict[str, Any] = {
            "@type": "TouristTrip",
            "@id": f"{package_url}#tourist-trip",
            "name": str(card.get("name") or "Curated Bali Package"),
            "url": package_url,
            "description": str(card.get("description") or description),
            "touristType": "Bali travelers",
            "provider": {"@id": organization_id},
            "mainEntityOfPage": package_url,
        }

        slug = str(card.get("slug") or "").strip()
        if slug:
            trip["identifier"] = slug

        cover_url = _absolute_url(card.get("cover_url"), base)
        if cover_url:
            trip["image"] = cover_url

        itinerary = _package_itinerary(card)
        if itinerary:
            trip["itinerary"] = itinerary

        price = _number(card.get("price"))
        currency = str(card.get("price_currency") or "").strip().upper()
        if price and price > 0 and currency:
            trip["offers"] = {
                "@type": "Offer",
                "url": package_url,
                "price": f"{price:.2f}",
                "priceCurrency": currency,
                "offeredBy": {"@id": organization_id},
                "seller": {"@id": organization_id},
            }

        list_items.append(
            {
                "@type": "ListItem",
                "position": position,
                "name": trip["name"],
                "url": package_url,
                "item": trip,
            }
        )

    collection_page: dict[str, Any] = {
        "@type": "CollectionPage",
        "@id": webpage_id,
        "url": page_url,
        "name": title,
        "description": description,
        "isPartOf": {"@id": website_id},
        "about": {"@id": organization_id},
        "publisher": {"@id": organization_id},
        "breadcrumb": {"@id": breadcrumb_id},
        "mainEntity": {"@id": item_list_id},
        "hasPart": {"@id": item_list_id},
        "inLanguage": "en",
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
            "publisher": {"@id": organization_id},
            "inLanguage": "en",
        },
        collection_page,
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
                    "item": page_url,
                },
            ],
        },
        {
            "@type": "ItemList",
            "@id": item_list_id,
            "url": page_url,
            "name": "Ready-Made Bali Packages",
            "description": description,
            "numberOfItems": len(list_items),
            "itemListOrder": "https://schema.org/ItemListOrderAscending",
            "itemListElement": list_items,
        },
    ]

    primary_image_url = next(
        (
            _absolute_url(card.get("cover_url"), base)
            for card in cards
            if card.get("cover_url")
        ),
        None,
    )
    if primary_image_url:
        graph.insert(
            1,
            {
                "@type": "ImageObject",
                "@id": primary_image_id,
                "url": primary_image_url,
                "contentUrl": primary_image_url,
                "caption": "Bro Dewata ready-made Bali travel packages",
            },
        )
        collection_page["primaryImageOfPage"] = {"@id": primary_image_id}
        collection_page["image"] = {"@id": primary_image_id}

    return _safe_json_for_script(
        {
            "@context": "https://schema.org",
            "@graph": graph,
        }
    )
