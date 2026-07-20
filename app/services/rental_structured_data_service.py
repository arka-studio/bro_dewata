from __future__ import annotations

import json
from typing import Any
from urllib.parse import urljoin

from app.core.config import settings
from app.core.public_site_config import PUBLIC_SITE_CONFIG

_LOGO_PATH = "/static/uploads/logos/LOGO%20VERTIKAL.webp"
_RENTAL_PATH = "/transportation/rental"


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


def _positive_int(value: Any) -> int | None:
    number = _number(value)
    if number is None or number <= 0:
        return None
    return int(number)


def _clean_text(value: Any) -> str:
    return str(value or "").strip()


def _known_text(value: Any) -> str:
    text = _clean_text(value)
    return "" if text.lower() in {"", "on request", "unknown", "n/a", "none"} else text


def _safe_json_for_script(payload: dict[str, Any]) -> str:
    return (
        json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        .replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
    )


def _priced_vehicle_entities(
    unit: dict[str, Any],
    *,
    page_url: str,
    base_url: str,
    organization_id: str,
    position: int,
) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """Build a Product/Vehicle and its Offer only when a real daily price exists."""
    daily_price = _number(unit.get("daily_price"))
    if daily_price is None or daily_price <= 0:
        return None

    detail_url = _absolute_url(unit.get("detail_url"), base_url) or page_url
    name = _clean_text(unit.get("name")) or f"Bali Rental Vehicle {position}"
    description = _clean_text(unit.get("description")) or "Rental vehicle for flexible travel in Bali."
    product_id = f"{detail_url}#vehicle"
    offer_id = f"{detail_url}#offer"
    formatted_price = f"{daily_price:.2f}"

    product: dict[str, Any] = {
        "@type": ["Product", "Vehicle"],
        "@id": product_id,
        "name": name,
        "url": detail_url,
        "description": description,
        "offers": {"@id": offer_id},
    }

    slug = _known_text(unit.get("slug"))
    if slug:
        product["sku"] = slug

    image_url = _absolute_url(unit.get("cover_url"), base_url)
    if image_url:
        product["image"] = image_url

    unit_type = _known_text(unit.get("unit_type"))
    if unit_type:
        product["vehicleConfiguration"] = unit_type
        product["category"] = unit_type

    brand = _known_text(unit.get("brand"))
    if brand:
        product["brand"] = {"@type": "Brand", "name": brand}

    model = _known_text(unit.get("model"))
    if model:
        product["model"] = model

    transmission = _known_text(unit.get("transmission"))
    if transmission:
        product["vehicleTransmission"] = transmission

    fuel = _known_text(unit.get("fuel"))
    if fuel:
        product["fuelType"] = fuel

    seats = _positive_int(unit.get("passenger_capacity"))
    if seats:
        product["vehicleSeatingCapacity"] = {
            "@type": "QuantitativeValue",
            "value": seats,
            "unitText": "PERSON",
        }

    properties: list[dict[str, Any]] = []
    rental_type = _known_text(unit.get("rental_type"))
    if rental_type:
        properties.append(
            {
                "@type": "PropertyValue",
                "name": "Rental type",
                "value": rental_type,
            }
        )

    minimum_days = _positive_int(unit.get("min_days"))
    if minimum_days:
        properties.append(
            {
                "@type": "PropertyValue",
                "name": "Minimum rental",
                "value": minimum_days,
                "unitText": "DAY",
            }
        )

    luggage = _positive_int(unit.get("luggage_capacity"))
    if luggage:
        properties.append(
            {
                "@type": "PropertyValue",
                "name": "Luggage capacity",
                "value": luggage,
                "unitText": "BAG",
            }
        )

    if properties:
        product["additionalProperty"] = properties

    offer: dict[str, Any] = {
        "@type": "Offer",
        "@id": offer_id,
        "url": detail_url,
        "name": f"{name} daily rental",
        "price": formatted_price,
        "priceCurrency": "IDR",
        "seller": {"@id": organization_id},
        "itemOffered": {"@id": product_id},
        "priceSpecification": {
            "@type": "UnitPriceSpecification",
            "price": formatted_price,
            "priceCurrency": "IDR",
            "unitText": "DAY",
        },
    }
    return product, offer


def build_rental_structured_data(
    rental_units: list[dict[str, Any]],
    *,
    title: str,
    description: str,
    hero_image: str | None = None,
    base_url: str | None = None,
) -> str:
    """Return safe JSON-LD for the public Bali car-rental listing page."""
    base = _base_url(base_url)
    home_url = f"{base}/"
    transportation_url = f"{base}/transportation"
    page_url = f"{base}{_RENTAL_PATH}"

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
            "Bro Dewata provides private Bali transportation, car rental, airport "
            "transfers, curated travel packages, and local trip support."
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

    products: list[dict[str, Any]] = []
    offers: list[dict[str, Any]] = []
    for position, unit in enumerate(rental_units, start=1):
        entities = _priced_vehicle_entities(
            unit,
            page_url=page_url,
            base_url=base,
            organization_id=organization_id,
            position=position,
        )
        if not entities:
            continue
        product, offer = entities
        products.append(product)
        offers.append(offer)

    offer_catalog: dict[str, Any] | None = None
    if offers:
        offer_catalog = {
            "@type": "OfferCatalog",
            "@id": catalog_id,
            "name": "Bro Dewata Bali Rental Vehicles",
            "description": "Published rental vehicles with a confirmed daily price.",
            "numberOfItems": len(offers),
            "itemListOrder": "https://schema.org/ItemListOrderAscending",
            "itemListElement": [
                {"@type": "Offer", "@id": offer["@id"]}
                for offer in offers
            ],
        }

    service: dict[str, Any] = {
        "@type": "Service",
        "@id": service_id,
        "name": "Bro Dewata Bali Car Rental",
        "url": page_url,
        "description": description,
        "serviceType": "Self-drive car rental in Bali",
        "category": "Car rental",
        "provider": {"@id": organization_id},
        "areaServed": {"@type": "AdministrativeArea", "name": "Bali"},
    }
    if offer_catalog:
        service["hasOfferCatalog"] = {"@id": catalog_id}
    if hero_url:
        service["image"] = {"@id": primary_image_id}

    webpage: dict[str, Any] = {
        "@type": "CollectionPage",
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
    if offer_catalog:
        webpage["hasPart"] = {"@id": catalog_id}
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
    ]

    if offer_catalog:
        graph.append(offer_catalog)
        graph.extend(products)
        graph.extend(offers)

    graph.extend(
        [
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
                        "name": "Car Rental",
                        "item": page_url,
                    },
                ],
            },
        ]
    )

    if hero_url:
        graph.insert(
            1,
            {
                "@type": "ImageObject",
                "@id": primary_image_id,
                "url": hero_url,
                "contentUrl": hero_url,
                "caption": "Self-drive rental vehicles available in Bali",
            },
        )

    return _safe_json_for_script(
        {
            "@context": "https://schema.org",
            "@graph": graph,
        }
    )
