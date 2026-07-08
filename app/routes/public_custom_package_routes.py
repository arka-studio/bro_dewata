from __future__ import annotations

import math
import re
from typing import Any, Optional
from urllib.parse import quote

import httpx
from fastapi import HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field

from app.core.config import settings
from app.core.database import get_collection
from app.routes import admin_packages

router = admin_packages.router
templates = Jinja2Templates(directory="app/templates")
templates.env.globals["BASE_URL"] = settings.BASE_URL

CUSTOM_DESTINATION_PAGE_SIZE = 10
CUSTOM_DESTINATION_MAX_PAGE_SIZE = 30
CUSTOM_DESTINATION_MIN_RATING = 4.0
CUSTOM_DESTINATION_MIN_REVIEWS = 50


class CustomLocationPayload(BaseModel):
    name: str = ""
    coordinates: Optional[list[float]] = None


class CustomDestinationPayload(BaseModel):
    slug: str
    name: str = ""
    coordinates: Optional[list[float]] = None
    estimated_stop_minutes: int = Field(default=90, ge=0, le=480)
    adult_ticket_price: float = 0
    child_ticket_price: float = 0
    ticket_currency: str = "IDR"
    ticket_required: bool = False


class CustomRoutePreviewPayload(BaseModel):
    pickup_location: CustomLocationPayload
    dropoff_location: Optional[CustomLocationPayload] = None
    same_as_pickup: bool = True
    destinations: list[CustomDestinationPayload] = Field(default_factory=list)
    start_time: str = "09:00"
    travel_style: str = "normal"
    vehicle_tier: str = "standart"
    adults: int = Field(default=2, ge=1, le=50)
    children: int = Field(default=0, ge=0, le=50)


def _whatsapp_number() -> str:
    return settings.BRO_DEWATA_WHATSAPP_NUMBER.strip().replace("+", "").replace(" ", "")


def _image_url(value: str | None) -> str:
    if not value:
        return "/static/uploads/units/tier-standart-b04bf6.webp"
    if value.startswith(("http://", "https://", "/")):
        return value
    return f"/{value}"


def _label(value: str | None, fallback: str = "Destination") -> str:
    if not value:
        return fallback
    return str(value).replace("_", " ").replace("-", " ").title()


def _category_key(value: str | None) -> str:
    return str(value or "destination").replace("_", "-").lower()


def _number(value: Any, default: float = 0.0) -> float:
    try:
        if value in (None, ""):
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def _int_number(value: Any, default: int = 0) -> int:
    try:
        if value in (None, ""):
            return default
        return int(float(value))
    except (TypeError, ValueError):
        return default


def _money(value: Any, currency: str = "IDR") -> str:
    amount = _number(value, 0)
    if amount <= 0:
        return "On request"
    if currency == "IDR":
        return f"IDR {int(round(amount)):,}"
    return f"{currency} {amount:,.0f}"


def _coords_from_value(value: Any) -> Optional[list[float]]:
    if isinstance(value, (list, tuple)) and len(value) >= 2:
        lng = _number(value[0], None)
        lat = _number(value[1], None)
        if lng is not None and lat is not None and -180 <= lng <= 180 and -90 <= lat <= 90:
            return [lng, lat]
    if isinstance(value, dict):
        nested = value.get("coordinates")
        nested_coords = _coords_from_value(nested)
        if nested_coords:
            return nested_coords
        lng = _number(value.get("lng") or value.get("longitude"), None)
        lat = _number(value.get("lat") or value.get("latitude"), None)
        if lng is not None and lat is not None and -180 <= lng <= 180 and -90 <= lat <= 90:
            return [lng, lat]
    return None


def _extract_coordinates(doc: dict) -> Optional[list[float]]:
    candidates = [
        doc.get("coordinates"),
        doc.get("koordinat"),
        (doc.get("koordinat") or {}).get("coordinates") if isinstance(doc.get("koordinat"), dict) else None,
        (doc.get("location") or {}).get("coordinates") if isinstance(doc.get("location"), dict) else None,
        (doc.get("geo") or {}).get("coordinates") if isinstance(doc.get("geo"), dict) else None,
    ]
    for value in candidates:
        coords = _coords_from_value(value)
        if coords:
            return coords
    return None


def _estimated_stop_minutes(doc: dict) -> int:
    explicit = _number(doc.get("estimated_stop_minutes") or doc.get("visit_duration_minutes"), 0)
    if explicit > 0:
        return int(explicit)
    tipe = str(doc.get("tipe_produk") or doc.get("category_id") or "").lower()
    if any(key in tipe for key in ["waterfall", "beach", "temple", "rice", "park", "attraction"]):
        return 90
    if any(key in tipe for key in ["restaurant", "cafe", "coffee"]):
        return 75
    return 90


def _first_valid_image(doc: dict) -> str | None:
    images = doc.get("images")
    if not isinstance(images, list):
        return None

    for item in images:
        if isinstance(item, str) and item.strip():
            return item.strip()
        if isinstance(item, dict):
            for key in ["url", "src", "image_url", "path"]:
                value = item.get(key)
                if isinstance(value, str) and value.strip():
                    return value.strip()
    return None


def _property_rating(doc: dict) -> float:
    direct = _number(doc.get("rating"), 0.0)
    source = doc.get("source") or {}
    source_rating = _number(source.get("rating"), 0.0) if isinstance(source, dict) else 0.0
    return max(direct, source_rating)


def _property_review_count(doc: dict) -> int:
    candidates = [
        doc.get("user_ratings_total"),
        doc.get("user_rating_count"),
        doc.get("reviews"),
        doc.get("review_count"),
    ]
    source = doc.get("source") or {}
    if isinstance(source, dict):
        candidates.extend([
            source.get("user_ratings_total"),
            source.get("user_rating_count"),
            source.get("reviews"),
            source.get("review_count"),
        ])
    return max(_int_number(value, 0) for value in candidates)


def _passes_custom_destination_quality(doc: dict) -> bool:
    return (
        _property_rating(doc) >= CUSTOM_DESTINATION_MIN_RATING
        and _property_review_count(doc) >= CUSTOM_DESTINATION_MIN_REVIEWS
        and bool(_first_valid_image(doc))
    )


def _mongo_number_expr(field_path: str) -> dict[str, Any]:
    return {
        "$convert": {
            "input": field_path,
            "to": "double",
            "onError": 0,
            "onNull": 0,
        }
    }


def _destination_quality_pipeline_stages() -> list[dict[str, Any]]:
    review_candidates = [
        _mongo_number_expr("$user_ratings_total"),
        _mongo_number_expr("$user_rating_count"),
        _mongo_number_expr("$reviews"),
        _mongo_number_expr("$review_count"),
        _mongo_number_expr("$source.user_ratings_total"),
        _mongo_number_expr("$source.user_rating_count"),
        _mongo_number_expr("$source.reviews"),
        _mongo_number_expr("$source.review_count"),
    ]

    return [
        {
            "$match": {
                "images.0": {"$exists": True, "$nin": [None, ""]},
            }
        },
        {
            "$addFields": {
                "_resolved_rating": {
                    "$max": [
                        _mongo_number_expr("$rating"),
                        _mongo_number_expr("$source.rating"),
                    ]
                },
                "_resolved_reviews": {"$max": review_candidates},
            }
        },
        {
            "$match": {
                "_resolved_rating": {"$gte": CUSTOM_DESTINATION_MIN_RATING},
                "_resolved_reviews": {"$gte": CUSTOM_DESTINATION_MIN_REVIEWS},
            }
        },
    ]


def _pricing_amount(doc: dict) -> float:
    return _number(doc.get("final_amount") or doc.get("amount"), 0)


def _is_child_price(doc: dict) -> bool:
    text = " ".join(str(doc.get(key) or "") for key in ["age_group", "visitor_type", "slug", "name"]).lower()
    return "child" in text or "kid" in text or "children" in text


def _is_adult_price(doc: dict) -> bool:
    text = " ".join(str(doc.get(key) or "") for key in ["age_group", "visitor_type", "slug", "name"]).lower()
    return "adult" in text or ("child" not in text and "kid" not in text and "children" not in text)


async def _ticket_pricing_for_property(doc: dict) -> dict:
    slug = doc.get("slug")
    name = doc.get("nama_tempat") or doc.get("name")
    object_id = str(doc.get("_id")) if doc.get("_id") else ""
    if not slug and not object_id:
        return {"adult": 0, "child": 0, "currency": "IDR", "ticket_required": False}

    or_terms = []
    for value in [slug, object_id, name]:
        if value:
            or_terms.extend([
                {"target.slug": value},
                {"target.id": value},
                {"target.name": value},
                {"property_slug": value},
                {"target_slug": value},
            ])

    prices = await get_collection("pricing").find({
        "is_active": {"$ne": False},
        "pricing_type": "entrance_ticket",
        "$or": or_terms,
    }).sort("sort_order", 1).to_list(length=20)

    adult_prices = [_pricing_amount(item) for item in prices if _pricing_amount(item) > 0 and _is_adult_price(item)]
    child_prices = [_pricing_amount(item) for item in prices if _pricing_amount(item) > 0 and _is_child_price(item)]
    all_prices = [_pricing_amount(item) for item in prices if _pricing_amount(item) > 0]
    currency = next((item.get("currency") for item in prices if item.get("currency")), "IDR")
    adult = min(adult_prices or all_prices or [0])
    child = min(child_prices or ([adult] if adult else []) or [0])
    return {
        "adult": adult,
        "child": child,
        "currency": currency,
        "ticket_required": bool(prices and adult > 0),
        "ticket_count": len(prices),
    }


async def _property_card(doc: dict) -> dict:
    address = doc.get("alamat") or {}
    cover = _first_valid_image(doc)
    name = doc.get("nama_tempat") or doc.get("name") or doc.get("slug") or "Destination"
    category = doc.get("tipe_produk") or doc.get("category_id") or "destination"
    category_key = _category_key(category)
    slug = doc.get("slug")
    region = ", ".join(part for part in [address.get("kecamatan"), address.get("kabupaten")] if part) or _label(category)
    ticket = await _ticket_pricing_for_property(doc)
    return {
        "slug": slug,
        "name": name,
        "category": _label(category),
        "category_key": category_key,
        "detail_url": f"/destinations/{category_key}/{slug}" if slug else "",
        "region": region,
        "image": _image_url(cover) if cover else "",
        "coordinates": _extract_coordinates(doc),
        "estimated_stop_minutes": _estimated_stop_minutes(doc),
        "rating": _property_rating(doc),
        "reviews": _property_review_count(doc),
        "adult_ticket_price": ticket["adult"],
        "child_ticket_price": ticket["child"],
        "ticket_currency": ticket["currency"],
        "ticket_required": ticket["ticket_required"],
        "ticket_price_text": _money(ticket["adult"], ticket["currency"]),
    }


def _destination_query(search: str = "", category: str = "all") -> dict:
    conditions: list[dict] = [
        {"is_published": {"$ne": False}},
        {"slug": {"$nin": [None, ""]}},
        {
            "$or": [
                {"coordinates": {"$exists": True}},
                {"koordinat": {"$exists": True}},
                {"location.coordinates": {"$exists": True}},
                {"geo.coordinates": {"$exists": True}},
            ]
        },
    ]

    search = (search or "").strip()
    if search:
        regex = {"$regex": re.escape(search), "$options": "i"}
        conditions.append({
            "$or": [
                {"nama_tempat": regex},
                {"name": regex},
                {"slug": regex},
                {"alamat.kecamatan": regex},
                {"alamat.kabupaten": regex},
            ]
        })

    category = (category or "all").strip().lower()
    if category and category != "all":
        category_pattern = re.escape(category).replace(r"\-", "[-_]")
        category_regex = {"$regex": f"^{category_pattern}$", "$options": "i"}
        conditions.append({
            "$or": [
                {"tipe_produk": category_regex},
                {"category_id": category_regex},
            ]
        })

    return {"$and": conditions}


async def _destination_categories() -> list[dict]:
    pipeline = [
        {"$match": _destination_query()},
        *_destination_quality_pipeline_stages(),
        {
            "$project": {
                "category": {"$ifNull": ["$tipe_produk", "$category_id"]},
            }
        },
        {
            "$group": {
                "_id": "$category",
                "count": {"$sum": 1},
            }
        },
        {"$sort": {"count": -1, "_id": 1}},
        {"$limit": 8},
    ]
    docs = await get_collection("properties").aggregate(pipeline).to_list(length=8)

    categories = []
    seen = set()
    for doc in docs:
        category = doc.get("_id") or "destination"
        key = _category_key(category)
        if key in seen:
            continue
        categories.append({"key": key, "label": _label(category)})
        seen.add(key)
    return categories


async def _destination_page(
    page: int = 1,
    per_page: int = CUSTOM_DESTINATION_PAGE_SIZE,
    search: str = "",
    category: str = "all",
) -> dict:
    page = max(int(page or 1), 1)
    per_page = min(max(int(per_page or CUSTOM_DESTINATION_PAGE_SIZE), 1), CUSTOM_DESTINATION_MAX_PAGE_SIZE)
    offset = (page - 1) * per_page
    collection = get_collection("properties")

    pipeline = [
        {"$match": _destination_query(search=search, category=category)},
        *_destination_quality_pipeline_stages(),
        {
            "$sort": {
                "_resolved_rating": -1,
                "_resolved_reviews": -1,
                "updated_at": -1,
                "created_at": -1,
                "nama_tempat": 1,
            }
        },
        {
            "$facet": {
                "items": [
                    {"$skip": offset},
                    {"$limit": per_page},
                ],
                "meta": [
                    {"$count": "total"},
                ],
            }
        },
    ]

    results = await collection.aggregate(pipeline).to_list(length=1)
    payload = results[0] if results else {}
    docs = payload.get("items") or []
    meta = payload.get("meta") or []
    total = int(meta[0].get("total", 0)) if meta else 0

    destination_cards = []
    for doc in docs:
        if not _passes_custom_destination_quality(doc):
            continue
        card = await _property_card(doc)
        if card.get("slug") and card.get("coordinates") and card.get("image"):
            destination_cards.append(card)

    total_pages = max(1, math.ceil(total / per_page)) if total else 1
    return {
        "destinations": destination_cards,
        "pagination": {
            "page": page,
            "per_page": per_page,
            "total": total,
            "total_pages": total_pages,
            "has_next": page < total_pages,
            "has_prev": page > 1,
            "showing": min(offset + len(destination_cards), total),
        },
    }


def _tier_sort_key(tier: dict) -> tuple:
    if tier.get("sort_order") is not None:
        return (0, tier.get("sort_order"))
    order = ["standart", "standard", "premium", "luxury", "minibus"]
    tier_id = str(tier.get("id") or tier.get("id_slug") or tier.get("slug") or tier.get("_id")).lower()
    return (1, order.index(tier_id) if tier_id in order else len(order), tier_id)


def _tier_price_10h(tier: dict) -> float:
    pricing = tier.get("pricing") or {}
    hourly = pricing.get("hourly") or {}
    for key in ["price_10h", "price_12h", "price_6h"]:
        value = _number(hourly.get(key), 0)
        if value > 0:
            return value
    distance = pricing.get("distance") or {}
    return _number(distance.get("min_charge") or distance.get("base_price"), 0)


def _tier_card(tier: dict) -> dict:
    tier_id = str(tier.get("id") or tier.get("id_slug") or tier.get("slug") or tier.get("_id")).lower()
    price = _tier_price_10h(tier)
    return {
        "id": tier_id,
        "label": tier.get("label") or tier_id.title(),
        "description": tier.get("description") or "Private Bali transport with driver.",
        "cover_url": _image_url(tier.get("cover_url")),
        "price_10h": price,
        "price_10h_text": _money(price, (tier.get("pricing") or {}).get("currency", "IDR")),
    }


def _daily_limit(style: str) -> int:
    style = (style or "normal").lower()
    if style == "relaxed":
        return 480
    if style in {"packed", "adventure"}:
        return 600
    return 540


def _valid_coords(coords: Optional[list[float]]) -> bool:
    return isinstance(coords, list) and len(coords) >= 2 and all(isinstance(v, (int, float)) for v in coords[:2])


async def _mapbox_route(points: list[list[float]]) -> tuple[float, float, Optional[dict], list[str]]:
    warnings: list[str] = []
    token = settings.MAPBOX_ACCESS_TOKEN or settings.MAPBOX_API
    if not token:
        warnings.append("Mapbox token is not configured. Using fallback duration estimate.")
        return 0, 0, None, warnings
    if len(points) < 2:
        warnings.append("Need at least pickup and drop-off coordinates for route calculation.")
        return 0, 0, None, warnings

    coordinates = ";".join(f"{p[0]},{p[1]}" for p in points)
    url = f"https://api.mapbox.com/directions/v5/mapbox/driving/{coordinates}"
    params = {
        "access_token": token,
        "geometries": "geojson",
        "overview": "full",
        "steps": "false",
        "alternatives": "false",
    }
    try:
        async with httpx.AsyncClient(timeout=12) as client:
            response = await client.get(url, params=params)
            response.raise_for_status()
            data = response.json()
    except Exception as exc:
        warnings.append(f"Mapbox route unavailable. Using fallback estimate. Reason: {exc.__class__.__name__}")
        return 0, 0, None, warnings

    routes = data.get("routes") or []
    if not routes:
        warnings.append("Mapbox returned no route. Using fallback estimate.")
        return 0, 0, None, warnings
    route = routes[0]
    return _number(route.get("distance"), 0) / 1000, _number(route.get("duration"), 0) / 60, route.get("geometry"), warnings


async def _estimate_transport_total(tier_id: str, days: int) -> tuple[float, str, str]:
    tier = await get_collection("master_tiers").find_one({"id": tier_id, "is_active": {"$ne": False}})
    if not tier:
        tier = await get_collection("master_tiers").find_one({"id_slug": tier_id, "is_active": {"$ne": False}})
    if not tier:
        return 0, "IDR", "On request"
    price = _tier_price_10h(tier)
    currency = (tier.get("pricing") or {}).get("currency", "IDR")
    total = price * max(days, 1)
    return total, currency, _money(total, currency)


def _estimate_ticket_total(destinations: list[CustomDestinationPayload], adults: int, children: int) -> tuple[float, str]:
    total = 0.0
    currency = "IDR"
    for destination in destinations:
        currency = destination.ticket_currency or currency
        total += max(adults, 0) * max(destination.adult_ticket_price, 0)
        total += max(children, 0) * max(destination.child_ticket_price or destination.adult_ticket_price, 0)
    return total, currency


@router.get("/packages/custom", response_class=HTMLResponse, tags=["Public Custom Package"])
async def custom_package_builder_page(request: Request):
    first_destination_page = await _destination_page(page=1, per_page=CUSTOM_DESTINATION_PAGE_SIZE)

    tiers = await get_collection("master_tiers").find({"is_active": {"$ne": False}}).to_list(length=80)
    tiers.sort(key=_tier_sort_key)
    tier_cards = [_tier_card(tier) for tier in tiers]
    categories = await _destination_categories()

    return templates.TemplateResponse(
        "public/custom_package_builder.html",
        {
            "request": request,
            "title": "Custom Bali Package Builder | Bro Dewata",
            "description": "Build a custom Bali itinerary with your own destinations, private transport, and route estimate.",
            "destinations": first_destination_page["destinations"],
            "destination_pagination": first_destination_page["pagination"],
            "categories": categories,
            "tiers": tier_cards,
            "mapbox_access_token": settings.MAPBOX_ACCESS_TOKEN,
            "google_maps_api_key": settings.GOOGLE_MAPS_API_KEY,
            "whatsapp_number": _whatsapp_number(),
        },
    )


@router.get("/api/packages/custom/destinations", tags=["Public Custom Package"])
async def custom_package_destinations(
    page: int = Query(default=1, ge=1),
    per_page: int = Query(default=CUSTOM_DESTINATION_PAGE_SIZE, ge=1, le=CUSTOM_DESTINATION_MAX_PAGE_SIZE),
    search: str = Query(default=""),
    category: str = Query(default="all"),
):
    return await _destination_page(page=page, per_page=per_page, search=search, category=category)


@router.post("/api/packages/custom/route-preview", tags=["Public Custom Package"])
async def custom_package_route_preview(payload: CustomRoutePreviewPayload):
    if not payload.destinations:
        return {
            "is_valid": False,
            "destination_count": 0,
            "distance_km": 0,
            "driving_duration_minutes": 0,
            "stop_duration_minutes": 0,
            "buffer_minutes": 0,
            "total_estimated_minutes": 0,
            "recommended_days": 1,
            "duration_per_day_hours": 10,
            "warnings": ["Please add at least one destination."],
            "pricing": {
                "transport_total": 0,
                "ticket_total": 0,
                "grand_total": 0,
                "currency": "IDR",
                "transport_total_text": "On request",
                "ticket_total_text": "On request",
                "grand_total_text": "On request",
            },
            "geometry": None,
        }

    pickup = payload.pickup_location.coordinates
    dropoff = payload.pickup_location.coordinates if payload.same_as_pickup else (payload.dropoff_location.coordinates if payload.dropoff_location else None)
    points: list[list[float]] = []
    if _valid_coords(pickup):
        points.append(pickup[:2])
    for destination in payload.destinations:
        if _valid_coords(destination.coordinates):
            points.append(destination.coordinates[:2])
    if _valid_coords(dropoff):
        points.append(dropoff[:2])

    distance_km, driving_minutes, geometry, warnings = await _mapbox_route(points)
    if driving_minutes <= 0:
        driving_minutes = max(45, len(payload.destinations) * 38)
        distance_km = max(8.0, len(payload.destinations) * 12.0)

    stop_minutes = sum(destination.estimated_stop_minutes for destination in payload.destinations)
    buffer_minutes = 30 + max(0, len(payload.destinations) - 1) * 10
    total_minutes = math.ceil(driving_minutes + stop_minutes + buffer_minutes)
    daily_limit = _daily_limit(payload.travel_style)
    recommended_days = max(1, math.ceil(total_minutes / daily_limit))
    is_valid = recommended_days <= 3
    if recommended_days > 3:
        warnings.append("This route may require more than 3 days. Please remove some destinations or contact Bro Dewata for a custom quote.")
    elif recommended_days > 1:
        warnings.append(f"This route is better as a {recommended_days}-day itinerary with 10 hours per day.")

    transport_total, currency, transport_total_text = await _estimate_transport_total(payload.vehicle_tier, recommended_days)
    ticket_total, ticket_currency = _estimate_ticket_total(payload.destinations, payload.adults, payload.children)
    pricing_currency = currency or ticket_currency or "IDR"
    grand_total = transport_total + ticket_total
    ticket_required_count = sum(1 for item in payload.destinations if item.ticket_required or item.adult_ticket_price > 0)
    if ticket_required_count:
        warnings.append(f"Entrance ticket estimate includes {ticket_required_count} destination(s). Final ticket prices may be confirmed by Bro Dewata team.")

    return {
        "is_valid": is_valid,
        "destination_count": len(payload.destinations),
        "distance_km": round(distance_km, 1),
        "driving_duration_minutes": int(round(driving_minutes)),
        "stop_duration_minutes": int(stop_minutes),
        "buffer_minutes": int(buffer_minutes),
        "total_estimated_minutes": int(total_minutes),
        "recommended_days": recommended_days,
        "duration_per_day_hours": 10,
        "daily_limit_minutes": daily_limit,
        "warnings": warnings,
        "geometry": geometry,
        "pricing": {
            "transport_total": transport_total,
            "ticket_total": ticket_total,
            "grand_total": grand_total,
            "currency": pricing_currency,
            "transport_total_text": transport_total_text,
            "ticket_total_text": _money(ticket_total, ticket_currency),
            "grand_total_text": _money(grand_total, pricing_currency),
            "note": "Estimated total includes private transport and available entrance ticket data. Final price may be confirmed by Bro Dewata team.",
        },
    }


@router.post("/api/packages/custom/booking", tags=["Public Custom Package"])
async def custom_package_booking(payload: dict):
    name = (payload.get("customer_name") or "").strip()
    whatsapp = (payload.get("whatsapp") or "").strip()
    if not name or not whatsapp:
        raise HTTPException(status_code=400, detail="Customer name and WhatsApp number are required.")

    now_payload = dict(payload)
    now_payload["booking_type"] = "custom_package"
    now_payload["status"] = "pending"
    result = await get_collection("bookings").insert_one(now_payload)
    selected_count = len(payload.get("selected_destinations") or [])
    estimate = ((payload.get("route_preview") or {}).get("pricing") or {}).get("grand_total_text") or "On request"
    message = f"Hi Bro Dewata! I want to request a custom Bali package. Name: {name}. Destinations: {selected_count}. Estimate: {estimate}. WhatsApp: {whatsapp}."
    return {
        "ok": True,
        "booking_id": str(result.inserted_id),
        "whatsapp_url": f"https://wa.me/{_whatsapp_number()}?text={quote(message)}",
    }
