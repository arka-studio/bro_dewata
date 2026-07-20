from __future__ import annotations

import json
import random
from urllib.parse import quote, urljoin

from fastapi import HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app.core.config import settings
from app.core.database import get_collection
from app.routes import admin_packages

router = admin_packages.router
templates = Jinja2Templates(directory="app/templates")
templates.env.globals["BASE_URL"] = settings.BASE_URL

DURATION_OPTIONS = {
    "price_6h": 6,
    "price_10h": 10,
    "price_12h": 12,
}

DURATION_TYPE_META = {
    "half-day": {"label": "Half Day", "hours": 6},
    "full-day": {"label": "Full Day", "hours": 10},
    "multi-day": {"label": "Multi-Day", "hours": 24},
}

PACKAGES_PAGE_TITLE = "Ready-Made Bali Packages | Bro Dewata"
PACKAGES_PAGE_DESCRIPTION = (
    "Browse ready-made Bali travel packages with curated destinations, "
    "private transport, and local WhatsApp support."
)


def _whatsapp_number() -> str:
    return settings.BRO_DEWATA_WHATSAPP_NUMBER.strip().replace("+", "").replace(" ", "")


def _image_url(value: str | None) -> str:
    if not value:
        return "/static/uploads/units/tier-standart-b04bf6.webp"
    if value.startswith(("http://", "https://", "/")):
        return value
    return f"/{value}"


def _label(value: str | None, fallback: str = "Package") -> str:
    if not value:
        return fallback
    return str(value).replace("_", " ").replace("-", " ").title()


def _number(value, default: float | None = None) -> float | None:
    if value in (None, ""):
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _money(value, currency: str = "IDR") -> str:
    amount = _number(value, None)
    if amount is None or amount <= 0:
        return "On request"
    if currency == "IDR":
        return f"IDR {int(round(amount)):,}"
    return f"{currency} {amount:,.0f}"


def _duration_key(package: dict) -> str:
    unit = package.get("unit") or {}
    duration_key = unit.get("duration_key") or package.get("duration_key")
    if duration_key in DURATION_OPTIONS:
        return duration_key
    hours = ((package.get("overtime_policy") or {}).get("included_duration_hours") or unit.get("included_duration_hours"))
    for key, value in DURATION_OPTIONS.items():
        if str(hours) == str(value):
            return key
    return "price_10h"


def _duration_hours(package: dict) -> int:
    unit = package.get("unit") or {}
    hours = unit.get("included_duration_hours") or (package.get("overtime_policy") or {}).get("included_duration_hours")
    try:
        if hours:
            return int(float(hours))
    except (TypeError, ValueError):
        pass
    return DURATION_OPTIONS.get(_duration_key(package), 10)


def _duration_type(package: dict, duration_hours: int | None = None) -> str:
    explicit = str(package.get("duration_type") or "").strip().lower().replace("_", "-")
    if explicit in DURATION_TYPE_META:
        return explicit
    hours = duration_hours if duration_hours is not None else _duration_hours(package)
    return "half-day" if hours <= 6 else "full-day" if hours <= 12 else "multi-day"


def _duration_label(duration_type: str, duration_hours: int) -> str:
    if duration_type == "multi-day":
        return DURATION_TYPE_META[duration_type]["label"]
    return f"{duration_hours}H"


def _route_status(package: dict) -> str:
    route = package.get("route") or {}
    if package.get("is_route_valid") is True:
        return "validated"
    status = route.get("status") or "unchecked"
    return str(status).replace("_", "-")


def _package_whatsapp_url(package: dict) -> str:
    name = package.get("name") or "a Bali package"
    message = f"Hi Bro Dewata! I want to ask about the package: {name}."
    return f"https://wa.me/{_whatsapp_number()}?text={quote(message)}"


async def _tier_starting_price(duration_key: str) -> float | None:
    tiers = await get_collection("master_tiers").find({"is_active": {"$ne": False}}).to_list(length=100)
    candidates = []
    for tier in tiers:
        pricing = tier.get("pricing") or {}
        hourly = pricing.get("hourly") or {}
        value = _number(hourly.get(duration_key), None)
        if value and value > 0:
            candidates.append(value)
    return min(candidates) if candidates else None


async def _package_starting_price(package: dict) -> tuple[float | None, str, str]:
    preview = package.get("pricing_preview") or {}
    currency = preview.get("currency") or ((package.get("unit") or {}).get("snapshot_pricing") or {}).get("currency") or "IDR"

    for key in ("estimated_total_for_2_adult", "estimated_total_2_adults", "unit_total", "unit_price"):
        value = _number(preview.get(key), None)
        if value and value > 0:
            suffix = "for 2 adults" if "estimated_total" in key else "per package"
            return value, currency, suffix

    unit_snapshot = ((package.get("unit") or {}).get("snapshot_pricing") or {})
    value = _number(unit_snapshot.get("unit_price"), None)
    if value and value > 0:
        return value, unit_snapshot.get("currency") or currency, "per package"

    tier_value = await _tier_starting_price(_duration_key(package))
    if tier_value:
        return tier_value, "IDR", "starting price"
    return None, currency, ""


async def _package_card(package: dict) -> dict:
    price, currency, suffix = await _package_starting_price(package)
    copywriting = package.get("copywriting") or {}
    description = (
        package.get("short_description")
        or copywriting.get("short_description")
        or package.get("description")
        or "A curated Bali itinerary with private transport and local support."
    )
    destinations = package.get("destinations") or []
    explicit_duration = str(package.get("duration_type") or "").strip().lower().replace("_", "-")
    duration_hours = DURATION_TYPE_META.get(explicit_duration, {}).get("hours") or _duration_hours(package)
    duration_type = _duration_type(package, duration_hours)
    card = {
        "name": package.get("name") or "Curated Bali Package",
        "slug": package.get("slug"),
        "description": description,
        "category": _label(package.get("category_id"), "Package"),
        "area": _label(package.get("package_area") or package.get("route_area"), "Bali"),
        "cover_url": _image_url(package.get("cover_url")),
        "destination_count": len(destinations),
        "duration_hours": duration_hours,
        "duration_type": duration_type,
        "duration_label": _duration_label(duration_type, duration_hours),
        "price": price,
        "price_currency": currency,
        "price_text": _money(price, currency),
        "price_suffix": suffix,
        "route_status": _route_status(package),
        "is_popular": package.get("is_popular") is True,
        "href": f"/packages/{package.get('slug')}",
        "whatsapp_url": _package_whatsapp_url(package),
        "destinations": destinations,
    }
    return card


def _absolute_public_url(value: str | None) -> str:
    base_url = settings.BASE_URL.rstrip("/") + "/"
    return urljoin(base_url, str(value or "").lstrip("/"))


def _packages_json_ld(cards: list[dict]) -> str:
    base_url = settings.BASE_URL.rstrip("/")
    page_url = f"{base_url}/packages"
    website_id = f"{base_url}/#website"
    organization_id = f"{base_url}/#organization"
    breadcrumb_id = f"{page_url}#breadcrumb"
    item_list_id = f"{page_url}#itemlist"

    list_items: list[dict] = []
    for position, card in enumerate(cards, start=1):
        package_url = _absolute_public_url(card.get("href"))
        trip: dict = {
            "@type": "TouristTrip",
            "@id": f"{package_url}#tourist-trip",
            "name": card.get("name") or "Curated Bali Package",
            "url": package_url,
            "description": card.get("description") or PACKAGES_PAGE_DESCRIPTION,
            "touristType": "Bali travelers",
            "provider": {"@id": organization_id},
        }

        cover_url = card.get("cover_url")
        if cover_url:
            trip["image"] = _absolute_public_url(cover_url)

        area = str(card.get("area") or "").strip()
        if area:
            trip["itinerary"] = {
                "@type": "Place",
                "name": area,
            }

        price = _number(card.get("price"), None)
        currency = str(card.get("price_currency") or "").strip()
        if price and price > 0 and currency:
            trip["offers"] = {
                "@type": "Offer",
                "url": package_url,
                "price": f"{price:.2f}",
                "priceCurrency": currency,
                "offeredBy": {"@id": organization_id},
            }

        list_items.append(
            {
                "@type": "ListItem",
                "position": position,
                "url": package_url,
                "item": trip,
            }
        )

    payload = {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "Organization",
                "@id": organization_id,
                "name": "Bro Dewata",
                "url": f"{base_url}/",
                "logo": {
                    "@type": "ImageObject",
                    "url": _absolute_public_url(
                        "/static/uploads/logos/LOGO%20VERTIKAL.webp"
                    ),
                },
            },
            {
                "@type": "WebSite",
                "@id": website_id,
                "url": f"{base_url}/",
                "name": "Bro Dewata",
                "publisher": {"@id": organization_id},
                "inLanguage": "en",
            },
            {
                "@type": "CollectionPage",
                "@id": f"{page_url}#webpage",
                "url": page_url,
                "name": PACKAGES_PAGE_TITLE,
                "description": PACKAGES_PAGE_DESCRIPTION,
                "isPartOf": {"@id": website_id},
                "breadcrumb": {"@id": breadcrumb_id},
                "mainEntity": {"@id": item_list_id},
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
                        "item": f"{base_url}/",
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
                "name": "Ready-Made Bali Packages",
                "numberOfItems": len(list_items),
                "itemListOrder": "https://schema.org/ItemListOrderAscending",
                "itemListElement": list_items,
            },
        ],
    }

    # The JSON is inserted inside a script element. Escaping these characters
    # prevents package text from terminating the element without changing data.
    return (
        json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        .replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
    )


def _inject_packages_json_ld(response, json_ld: str):
    marker = 'id="packages-json-ld"'
    html = response.body.decode("utf-8")
    if marker in html or "</head>" not in html:
        return response

    script = (
        '<script id="packages-json-ld" type="application/ld+json">'
        f"{json_ld}</script>\n"
    )
    response.body = html.replace("</head>", f"{script}</head>", 1).encode("utf-8")
    response.headers["content-length"] = str(len(response.body))
    return response


@router.get("/packages", response_class=HTMLResponse, tags=["Public Packages"])
async def packages_page(request: Request, q: str = Query(""), duration: str = Query("all")):
    query: dict = {"is_published": True}
    if q:
        query["$or"] = [
            {"name": {"$regex": q, "$options": "i"}},
            {"description": {"$regex": q, "$options": "i"}},
            {"package_area": {"$regex": q, "$options": "i"}},
        ]
    docs = await get_collection("packages").find(query).sort([("is_popular", -1), ("updated_at", -1)]).to_list(length=120)
    cards = [await _package_card(doc) for doc in docs]
    if duration in {"half-day", "full-day", "multi-day"}:
        cards = [card for card in cards if card.get("duration_type") == duration]

    hero_candidates = [card for card in cards if card.get("cover_url")] or cards
    hero_package = random.choice(hero_candidates) if hero_candidates else None
    response = templates.TemplateResponse(
        "public/packages.html",
        {
            "request": request,
            "title": PACKAGES_PAGE_TITLE,
            "description": PACKAGES_PAGE_DESCRIPTION,
            "packages": cards,
            "hero_package": hero_package,
            "current_q": q,
            "current_duration": duration,
            "whatsapp_number": _whatsapp_number(),
        },
    )
    return _inject_packages_json_ld(response, _packages_json_ld(cards))


@router.get("/packages/{slug}", response_class=HTMLResponse, tags=["Public Packages"])
async def package_detail_page(request: Request, slug: str):
    package = await get_collection("packages").find_one({"slug": slug, "is_published": True})
    if not package:
        raise HTTPException(status_code=404, detail="Package not found.")
    card = await _package_card(package)
    return templates.TemplateResponse(
        "public/package_detail.html",
        {
            "request": request,
            "title": f"{card['name']} | Bro Dewata Packages",
            "description": card["description"],
            "package": card,
            "raw_package": package,
            "whatsapp_number": _whatsapp_number(),
        },
    )
