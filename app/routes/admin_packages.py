"""Admin package builder routes."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import logging
import re
from typing import Any

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
import httpx

from app.core.auth import require_admin
from app.core.config import settings
from app.core.database import get_collection

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")
logger = logging.getLogger(__name__)

DURATION_OPTIONS = {
    "price_6h": 6,
    "price_10h": 10,
    "price_12h": 12,
}
PACKAGE_AREAS = {
    "uluwatu": "Uluwatu",
    "ubud": "Ubud",
    "canggu": "Canggu",
    "seminyak": "Seminyak",
    "kintamani": "Kintamani",
    "bedugul": "Bedugul",
    "east_bali": "East Bali",
    "north_bali": "North Bali",
    "nusa_penida": "Nusa Penida",
    "custom": "Custom",
}
AREA_KEYWORDS = {
    "uluwatu": ["uluwatu", "ungasan", "pecatu", "jimbaran", "pandawa", "gwk", "garuda wisnu kencana", "kuta sel"],
    "ubud": ["ubud", "tegalalang", "tegallalang", "gianyar", "sayan", "mas"],
    "canggu": ["canggu", "berawa", "batu bolong", "pererenan", "tibubeneng"],
    "seminyak": ["seminyak", "petitenget", "kerobokan", "legian"],
    "kintamani": ["kintamani", "batur", "bangli", "penelokan"],
    "bedugul": ["bedugul", "baturiti", "tabanan", "beratan", "ulun danu"],
    "east_bali": ["karangasem", "amed", "candidasa", "sidemen", "besakih", "tirta gangga"],
    "north_bali": ["buleleng", "lovina", "singaraja", "munduk", "banjar"],
    "nusa_penida": ["nusa penida", "penida", "klungkung"],
}
AREA_GEOFENCES = {
    "uluwatu": {"lng_min": 115.05, "lng_max": 115.24, "lat_min": -8.88, "lat_max": -8.70},
    "ubud": {"lng_min": 115.22, "lng_max": 115.35, "lat_min": -8.58, "lat_max": -8.42},
    "canggu": {"lng_min": 115.10, "lng_max": 115.18, "lat_min": -8.68, "lat_max": -8.58},
    "seminyak": {"lng_min": 115.15, "lng_max": 115.20, "lat_min": -8.72, "lat_max": -8.65},
    "kintamani": {"lng_min": 115.28, "lng_max": 115.48, "lat_min": -8.35, "lat_max": -8.15},
    "bedugul": {"lng_min": 115.12, "lng_max": 115.24, "lat_min": -8.36, "lat_max": -8.22},
    "east_bali": {"lng_min": 115.45, "lng_max": 115.75, "lat_min": -8.62, "lat_max": -8.20},
    "north_bali": {"lng_min": 114.95, "lng_max": 115.35, "lat_min": -8.30, "lat_max": -8.05},
    "nusa_penida": {"lng_min": 115.43, "lng_max": 115.65, "lat_min": -8.85, "lat_max": -8.62},
}
ACTIVITY_DURATIONS = {
    "tourist_attraction": 60,
    "touristattraction": 60,
    "temple": 60,
    "beach": 60,
    "restaurant": 60,
    "seafoodrestaurant": 60,
    "water_sport": 120,
    "watersport": 120,
    "surf": 150,
    "mtb": 180,
    "jeep_tour": 180,
    "jeeptour": 180,
    "hiking_trail": 180,
    "hikingtrail": 180,
    "point_of_interest": 45,
}
SUSPICIOUS_COORDINATES = {(115.188916, -8.409518)}


def _serialize(value: Any) -> Any:
    if isinstance(value, ObjectId):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, list):
        return [_serialize(item) for item in value]
    if isinstance(value, dict):
        return {key: _serialize(item) for key, item in value.items()}
    return value


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "new-package"


def _image_url(path: str | None) -> str:
    if not path:
        return ""
    if path.startswith(("http://", "https://", "/")):
        return path
    return f"/{path}"


def _number(value: Any, default: float | None = None) -> float | None:
    if value in (None, ""):
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _infer_package_area(package: dict) -> str:
    explicit = str(package.get("package_area") or package.get("route_area") or "").strip()
    if explicit in PACKAGE_AREAS:
        return explicit
    haystack = f"{package.get('name') or ''} {package.get('slug') or ''} {package.get('category_id') or ''}".lower()
    for area, keywords in AREA_KEYWORDS.items():
        if any(keyword in haystack for keyword in keywords):
            return area
    return "custom"


def _activity_duration(destination: dict) -> int:
    tipe = str(destination.get("tipe_produk") or destination.get("category_id") or destination.get("type") or "").lower()
    compact = re.sub(r"[^a-z0-9]+", "", tipe)
    normalized = re.sub(r"[^a-z0-9]+", "_", tipe).strip("_")
    return ACTIVITY_DURATIONS.get(normalized) or ACTIVITY_DURATIONS.get(compact) or 60


def _coordinate_key(coordinates: list[Any]) -> tuple[float, float] | None:
    if len(coordinates or []) != 2:
        return None
    lng = _number(coordinates[0])
    lat = _number(coordinates[1])
    if lng is None or lat is None:
        return None
    return (round(float(lng), 6), round(float(lat), 6))


def _coordinate_in_area(coordinates: list[Any], area: str) -> bool:
    key = _coordinate_key(coordinates)
    box = AREA_GEOFENCES.get(area)
    if not key or not box:
        return False
    lng, lat = key
    return box["lng_min"] <= lng <= box["lng_max"] and box["lat_min"] <= lat <= box["lat_max"]


def _destination_matches_area(destination: dict, area: str) -> bool:
    if area == "custom":
        return True
    if _coordinate_in_area(destination.get("coordinates") or [], area):
        return True
    keywords = AREA_KEYWORDS.get(area, [])
    address = destination.get("alamat") or {}
    haystack = " ".join([
        str(destination.get("region_slug") or ""),
        str(destination.get("slug") or ""),
        str(destination.get("name") or ""),
        str(destination.get("jalur_wisata") or ""),
        str(address.get("kecamatan") or ""),
        str(address.get("kabupaten") or ""),
        str(address.get("provinsi") or ""),
    ]).lower()
    return any(keyword in haystack for keyword in keywords)


def _mapbox_token() -> str:
    return (getattr(settings, "MAPBOX_ACCESS_TOKEN", "") or getattr(settings, "MAPBOX_API", "") or "").strip()


def get_pagination_items(current_page: int, total_pages: int) -> list[int | str]:
    if total_pages <= 7:
        return list(range(1, total_pages + 1))
    if current_page <= 4:
        return [1, 2, 3, 4, "...", total_pages]
    if current_page >= total_pages - 3:
        return [1, "...", total_pages - 3, total_pages - 2, total_pages - 1, total_pages]
    return [1, "...", current_page - 2, current_page - 1, current_page, current_page + 1, current_page + 2, "...", total_pages]


async def _get_package(slug: str) -> dict:
    package = await get_collection("packages").find_one({"slug": slug})
    if not package:
        raise HTTPException(status_code=404, detail="Package not found.")
    item = _serialize(package)
    item["is_listing_published"] = package.get("is_published") is not False
    item["is_popular"] = package.get("is_popular") is True
    return item


async def _category_options() -> list[dict]:
    docs = await get_collection("master_categories").find({"is_active": {"$ne": False}}).sort("label", 1).to_list(length=300)
    options = [{"id": doc.get("id"), "label": doc.get("label") or doc.get("id")} for doc in docs]
    if not any(option.get("id") == "tour-package" for option in options):
        options.insert(0, {"id": "tour-package", "label": "Tour Package"})
    return options


async def _transport_options() -> list[dict]:
    query = {
        "is_published": {"$ne": False},
        "$or": [
            {"category_id": {"$regex": "transport|charter|transfer", "$options": "i"}},
            {"transport": {"$ne": None}},
        ],
    }
    docs = await get_collection("products").find(query).sort("name", 1).to_list(length=300)
    items = []
    for doc in docs:
        pricing = _serialize(doc.get("pricing") or {})
        transport = doc.get("transport") or {}
        specs = transport.get("specifications") or {}
        items.append({
            "id": str(doc.get("_id")),
            "slug": doc.get("slug"),
            "name": doc.get("name"),
            "category_id": doc.get("category_id"),
            "capacity": specs.get("capacity") or specs.get("seats") or transport.get("capacity"),
            "pricing": pricing,
            "overtime_per_hour": pricing.get("overtime_per_hour") or pricing.get("overtime_rate"),
        })
    return items


async def _property_options() -> list[dict]:
    docs = await get_collection("properties").find({"is_published": {"$ne": False}}).sort("nama_tempat", 1).to_list(length=500)
    slugs = [doc.get("slug") for doc in docs if doc.get("slug")]
    pricing_counts = {}
    if slugs:
        cursor = get_collection("pricing").aggregate([
            {"$match": {
                "target.source": "properties",
                "target.slug": {"$in": slugs},
                "pricing_type": "entrance_ticket",
                "is_active": {"$ne": False},
            }},
            {"$group": {"_id": "$target.slug", "count": {"$sum": 1}}},
        ])
        async for row in cursor:
            pricing_counts[row["_id"]] = row["count"]

    items = []
    for doc in docs:
        address = doc.get("alamat") or {}
        coords = ((doc.get("koordinat") or {}).get("coordinates") or [])
        items.append({
            "id": str(doc.get("_id")),
            "slug": doc.get("slug"),
            "name": doc.get("nama_tempat") or doc.get("slug"),
            "tipe_produk": doc.get("tipe_produk"),
            "region_slug": doc.get("region_slug"),
            "jalur_wisata": doc.get("jalur_wisata"),
            "kabupaten": address.get("kabupaten"),
            "provinsi": address.get("provinsi"),
            "coordinates": coords if len(coords) == 2 else [],
            "image_count": len(doc.get("images") or []),
            "has_ticket_pricing": pricing_counts.get(doc.get("slug"), 0) > 0,
        })
    return items


async def _build_pricing_preview(package: dict) -> dict:
    unit = package.get("unit") or {}
    destinations = package.get("destinations") or []
    snapshot = unit.get("snapshot_pricing") or {}
    currency = snapshot.get("currency") or "IDR"
    unit_price = _number(snapshot.get("unit_price"), 0) or 0
    adult_total = 0.0
    child_total = 0.0
    missing = []

    for destination in destinations:
        if destination.get("ticket_required") is False:
            continue
        docs = await get_collection("pricing").find({
            "target.source": "properties",
            "target.slug": destination.get("slug"),
            "pricing_type": "entrance_ticket",
            "is_active": {"$ne": False},
        }).to_list(length=100)
        if not docs:
            missing.append(destination.get("name") or destination.get("slug"))
            continue
        adults = [doc for doc in docs if doc.get("age_group") in ("adult", "all")]
        children = [doc for doc in docs if doc.get("age_group") == "child"]
        adult_total += min((_number(doc.get("final_amount"), _number(doc.get("amount"), 0)) or 0) for doc in (adults or docs))
        if children:
            child_total += min((_number(doc.get("final_amount"), _number(doc.get("amount"), 0)) or 0) for doc in children)

    preview = {
        "currency": currency,
        "unit_price": unit_price,
        "unit_total": unit_price,
        "adult_ticket_total_per_person": adult_total,
        "child_ticket_total_per_person": child_total,
        "estimated_ticket_total_adult": adult_total,
        "estimated_ticket_total_child": child_total,
        "estimated_total_2_adults": unit_price + (adult_total * 2),
        "estimated_total_2_adults_1_child": unit_price + (adult_total * 2) + child_total if child_total else None,
        "estimated_total_for_2_adult": unit_price + (adult_total * 2),
        "missing_ticket_pricing": missing,
        "note": "Final ticket total depends on the number of participants.",
    }
    return preview


def _route_status(duration_minutes: float, included_hours: int) -> tuple[str, list[str]]:
    warnings = []
    included_minutes = included_hours * 60
    if duration_minutes > included_minutes:
        warnings.append(
            f"This route is not recommended because driving time exceeds the {included_hours}-hour package duration."
        )
        return "blocked", warnings
    if duration_minutes > included_minutes * 0.65:
        warnings.append(
            f"This route is close to the {included_hours}-hour limit. Admin confirmation is recommended before publishing."
        )
        return "warning", warnings
    return "good", ["Route looks good. Suggested order has been optimized."]


async def _missing_ticket_pricing(destinations: list[dict]) -> list[str]:
    missing = []
    for destination in destinations:
        if destination.get("ticket_required") is False:
            continue
        pricing_types = ["entrance_ticket", "activity"]
        exists = await get_collection("pricing").find_one({
            "target.source": "properties",
            "target.slug": destination.get("slug"),
            "pricing_type": {"$in": pricing_types},
            "is_active": {"$ne": False},
        })
        if not exists:
            missing.append(destination.get("name") or destination.get("slug"))
    return missing


async def _apply_business_validation(package: dict, route: dict, destinations: list[dict], included_hours: int) -> dict:
    area = _infer_package_area(package)
    included_minutes = int(included_hours * 60)
    driving_minutes = float(route.get("estimated_duration_minutes") or 0)
    activity_minutes = sum(_activity_duration(destination) for destination in destinations)
    buffer_minutes = len(destinations) * 15
    total_trip_minutes = driving_minutes + activity_minutes + buffer_minutes
    driving_ratio = driving_minutes / included_minutes if included_minutes else 0
    blocked_reasons: list[str] = []
    warnings: list[str] = []

    if len(destinations) < 2:
        blocked_reasons.append("At least two destinations are required.")

    if area != "custom" and destinations:
        matches = sum(1 for destination in destinations if _destination_matches_area(destination, area))
        area_match_score = round(matches / len(destinations), 2)
        if area_match_score < 0.5:
            blocked_reasons.append(f"Selected destinations do not match the {PACKAGE_AREAS.get(area, area)} package area.")
    else:
        area_match_score = 1 if area == "custom" else 0

    if total_trip_minutes > included_minutes:
        blocked_reasons.append(f"Selected activities do not fit within a {included_hours}-hour package.")
    elif total_trip_minutes > included_minutes * 0.85:
        warnings.append("This package is very tight and may feel rushed.")

    if driving_ratio > 0.55:
        blocked_reasons.append("Driving time is too high compared to the package duration.")
    elif driving_ratio > 0.40:
        warnings.append("Driving time is high compared to the package duration.")

    leg_durations = route.get("leg_duration_minutes") or []
    if any(duration > 90 for duration in leg_durations):
        blocked_reasons.append("One or more destinations are too far apart.")
    elif any(duration > 60 for duration in leg_durations):
        warnings.append("One or more destinations are far apart.")

    coordinate_counts: dict[tuple[float, float], int] = {}
    for destination in destinations:
        key = _coordinate_key(destination.get("coordinates") or [])
        if key:
            coordinate_counts[key] = coordinate_counts.get(key, 0) + 1
    duplicate_coordinates_found = any(count > 1 for count in coordinate_counts.values())
    suspicious_found = any(
        count > 1 and key in SUSPICIOUS_COORDINATES
        for key, count in coordinate_counts.items()
    )
    if suspicious_found:
        blocked_reasons.append("One or more destinations may have placeholder or incorrect coordinates.")
    elif duplicate_coordinates_found:
        warnings.append("Some destinations have identical coordinates. Please verify location data.")

    missing_ticket_pricing = await _missing_ticket_pricing(destinations)
    for name in missing_ticket_pricing:
        warnings.append(f"Ticket pricing is missing for {name}.")

    status = "blocked" if blocked_reasons else "warning" if warnings else "good"
    route["status"] = status
    route["route_score"] = status
    route["warning_messages"] = warnings + blocked_reasons
    route["blocked_reasons"] = blocked_reasons
    route["business_validation"] = {
        "package_area": area,
        "area_match_score": area_match_score,
        "driving_ratio": round(driving_ratio, 2),
        "estimated_activity_minutes": activity_minutes,
        "estimated_buffer_minutes": buffer_minutes,
        "estimated_total_trip_minutes": round(total_trip_minutes),
        "included_duration_minutes": included_minutes,
        "duplicate_coordinates_found": duplicate_coordinates_found,
        "suspicious_coordinates_found": suspicious_found,
        "missing_ticket_pricing": missing_ticket_pricing,
        "leg_duration_minutes": leg_durations,
    }
    route["warning_acknowledged"] = False
    route["warning_acknowledged_at"] = None
    return route


async def _call_mapbox(destinations: list[dict], included_hours: int) -> dict:
    token = _mapbox_token()
    if not token:
        raise HTTPException(status_code=400, detail="Mapbox token is not configured.")

    coords = []
    for destination in destinations:
        coordinate = destination.get("coordinates") or []
        if len(coordinate) != 2:
            raise HTTPException(status_code=400, detail=f"Invalid coordinates for {destination.get('slug')}")
        coords.append(f"{coordinate[0]},{coordinate[1]}")

    url = f"https://api.mapbox.com/optimized-trips/v1/mapbox/driving/{';'.join(coords)}"
    params = {"access_token": token, "geometries": "geojson", "overview": "full", "roundtrip": "false", "source": "first", "destination": "last"}
    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.get(url, params=params)
    if response.status_code >= 400:
        raise HTTPException(status_code=400, detail=f"Mapbox route check failed: {response.text[:240]}")
    data = response.json()
    trips = data.get("trips") or []
    if not trips:
        raise HTTPException(status_code=400, detail="Mapbox did not return a route.")
    trip = trips[0]
    leg_duration_minutes = [
        round((leg.get("duration") or 0) / 60)
        for leg in (trip.get("legs") or [])
    ]
    waypoints = data.get("waypoints") or []
    ordered = sorted(enumerate(waypoints), key=lambda item: item[1].get("waypoint_index", 0))
    optimized_order = [
        destinations[original_index].get("slug")
        for original_index, _waypoint in ordered
        if original_index < len(destinations)
    ] or [destination.get("slug") for destination in destinations]
    duration_minutes = (trip.get("duration") or 0) / 60
    status, warnings = _route_status(duration_minutes, included_hours)
    return {
        "provider": "mapbox",
        "profile": "driving",
        "status": status,
        "route_score": 100 if status == "good" else 60 if status == "warning" else 0,
        "estimated_duration_minutes": round(duration_minutes),
        "estimated_distance_km": round((trip.get("distance") or 0) / 1000, 1),
        "leg_duration_minutes": leg_duration_minutes,
        "optimized_order": optimized_order,
        "warning_messages": warnings,
        "geometry": trip.get("geometry"),
        "checked_at": _now(),
    }


def _package_summary(item: dict) -> dict:
    route = item.get("route") or {}
    unit = item.get("unit") or {}
    return {
        "slug": item.get("slug"),
        "name": item.get("name"),
        "category_id": item.get("category_id"),
        "unit_name": unit.get("name"),
        "destination_count": len(item.get("destinations") or []),
        "route_status": route.get("status") or "unchecked",
        "thumbnail": _image_url(item.get("cover_url")),
        "is_listing_published": item.get("is_published") is True,
        "is_popular": item.get("is_popular") is True,
        "is_route_valid": item.get("is_route_valid") is True,
        "updated_at": item.get("updated_at"),
    }


@router.get("/admin/packages", response_class=HTMLResponse)
async def admin_packages_list(
    request: Request,
    status: str = Query("all"),
    search: str = Query(""),
    page: int = Query(1, ge=1),
    limit: int = Query(50, ge=1, le=200),
    admin: dict = Depends(require_admin),
):
    query: dict[str, Any] = {}
    if status == "published":
        query["is_published"] = True
    elif status in {"hidden", "draft"}:
        query["is_published"] = {"$ne": True}
    elif status == "popular":
        query["is_popular"] = True
    elif status != "all":
        raise HTTPException(status_code=400, detail="Invalid status filter.")
    if search:
        query["$or"] = [
            {"name": {"$regex": search, "$options": "i"}},
            {"slug": {"$regex": search, "$options": "i"}},
        ]

    docs = await get_collection("packages").find(query).sort("updated_at", -1).to_list(length=1000)
    items = [_package_summary(_serialize(doc)) for doc in docs]
    total_items = len(items)
    total_pages = max(1, (total_items + limit - 1) // limit)
    current_page = min(page, total_pages)
    start = (current_page - 1) * limit
    counts = {
        "all": await get_collection("packages").count_documents({}),
        "published": await get_collection("packages").count_documents({"is_published": True}),
        "hidden": await get_collection("packages").count_documents({"is_published": {"$ne": True}}),
        "popular": await get_collection("packages").count_documents({"is_popular": True}),
    }
    return templates.TemplateResponse("admin/packages/list.html", {
        "request": request,
        "title": "Packages - Bro Dewata Admin",
        "admin": admin,
        "items": items[start:start + limit],
        "current_status": status,
        "search": search,
        "counts": counts,
        "pagination": {
            "page": current_page,
            "limit": limit,
            "total_items": total_items,
            "total_pages": total_pages,
            "has_prev": current_page > 1,
            "has_next": current_page < total_pages,
            "prev_page": current_page - 1,
            "next_page": current_page + 1,
            "start_item": start + 1 if total_items else 0,
            "end_item": min(start + limit, total_items),
            "page_items": get_pagination_items(current_page, total_pages),
        },
    })


@router.get("/admin/packages/new", response_class=HTMLResponse)
async def admin_package_new(request: Request, admin: dict = Depends(require_admin)):
    return templates.TemplateResponse("admin/packages/new.html", {
        "request": request,
        "title": "New Package - Bro Dewata Admin",
        "admin": admin,
        "categories": await _category_options(),
        "package_areas": PACKAGE_AREAS,
    })


@router.get("/admin/packages/{slug}/edit", response_class=HTMLResponse)
async def admin_package_edit(slug: str, admin: dict = Depends(require_admin)):
    return RedirectResponse(url=f"/admin/packages/{slug}/builder", status_code=302)


@router.get("/admin/packages/{slug}/builder", response_class=HTMLResponse)
async def admin_package_builder(slug: str, request: Request, admin: dict = Depends(require_admin)):
    package = await _get_package(slug)
    preview = await _build_pricing_preview(package)
    return templates.TemplateResponse("admin/packages/builder.html", {
        "request": request,
        "title": f"Package Builder - {package.get('name')}",
        "admin": admin,
        "package": package,
        "package_json": json.dumps(package),
        "categories": await _category_options(),
        "package_areas": PACKAGE_AREAS,
        "products": await _transport_options(),
        "properties": await _property_options(),
        "pricing_preview": preview,
    })


@router.get("/admin/packages/{slug}/pricing-preview", response_class=HTMLResponse)
async def admin_package_pricing_preview(slug: str, request: Request, admin: dict = Depends(require_admin)):
    package = await _get_package(slug)
    return templates.TemplateResponse("admin/packages/pricing_preview.html", {
        "request": request,
        "title": f"Pricing Preview - {package.get('name')}",
        "admin": admin,
        "package": package,
        "pricing_preview": await _build_pricing_preview(package),
    })


@router.get("/admin/packages/{slug}/copywriting", response_class=HTMLResponse)
async def admin_package_copywriting(slug: str, request: Request, admin: dict = Depends(require_admin)):
    package = await _get_package(slug)
    return templates.TemplateResponse("admin/packages/copywriting.html", {
        "request": request,
        "title": f"Copywriting - {package.get('name')}",
        "admin": admin,
        "package": package,
        "package_json": json.dumps(package),
    })


@router.get("/api/admin/packages")
async def list_packages_api(status: str = Query("all"), search: str = Query(""), page: int = Query(1, ge=1), limit: int = Query(50, ge=1, le=200), admin: dict = Depends(require_admin)):
    query: dict[str, Any] = {}
    if status == "published":
        query["is_published"] = True
    elif status in {"hidden", "draft"}:
        query["is_published"] = {"$ne": True}
    elif status == "popular":
        query["is_popular"] = True
    elif status != "all":
        raise HTTPException(status_code=400, detail="Invalid status filter.")
    if search:
        query["$or"] = [{"name": {"$regex": search, "$options": "i"}}, {"slug": {"$regex": search, "$options": "i"}}]
    docs = await get_collection("packages").find(query).sort("updated_at", -1).to_list(length=1000)
    total_items = len(docs)
    total_pages = max(1, (total_items + limit - 1) // limit)
    current_page = min(page, total_pages)
    start = (current_page - 1) * limit
    return {"items": [_serialize(doc) for doc in docs[start:start + limit]], "pagination": {"page": current_page, "limit": limit, "total_items": total_items, "total_pages": total_pages}}


@router.post("/api/admin/packages")
async def create_package_api(request: Request, admin: dict = Depends(require_admin)):
    payload = await request.json()
    name = str(payload.get("name") or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="Package name is required.")
    slug = _slugify(str(payload.get("slug") or name))
    if await get_collection("packages").find_one({"slug": slug}):
        raise HTTPException(status_code=400, detail="Package slug already exists.")
    now = _now()
    doc = {
        "name": name,
        "slug": slug,
        "category_id": str(payload.get("category_id") or "tour-package").strip(),
        "package_area": str(payload.get("package_area") or "custom").strip(),
        "route_area": str(payload.get("package_area") or "custom").strip(),
        "vendor_slug": str(payload.get("vendor_slug") or "bro-dewata").strip(),
        "description": "",
        "short_description": "",
        "cover_url": str(payload.get("cover_url") or "").strip(),
        "images": [],
        "unit": None,
        "participants_rule": {"min_pax": 1, "max_pax": None},
        "destinations": [],
        "route": {"provider": "mapbox", "profile": "driving", "status": "unchecked", "route_score": None, "estimated_duration_minutes": None, "estimated_distance_km": None, "optimized_order": [], "warning_messages": [], "blocked_reasons": [], "business_validation": {}, "geometry": None, "checked_at": None, "warning_acknowledged": False, "warning_acknowledged_at": None},
        "pricing_preview": {"currency": "IDR", "unit_total": 0, "estimated_ticket_total_adult": 0, "estimated_ticket_total_child": 0, "estimated_total_for_2_adult": 0, "note": "Final ticket total depends on the number of participants."},
        "overtime_policy": {"included_duration_hours": None, "overtime_per_hour": None, "grace_minutes": 30, "rounding": "per_started_hour", "note": "Overtime will only be charged if the trip exceeds the included duration."},
        "includes": [],
        "excludes": [],
        "conditions": [],
        "copywriting": {"seo_title": "", "seo_description": "", "short_description": "", "long_description": "", "highlights": [], "itinerary": [], "faqs": []},
        "is_published": bool(payload.get("is_published", False)),
        "is_popular": bool(payload.get("is_popular", False)),
        "is_route_valid": False,
        "created_at": now,
        "updated_at": now,
    }
    if doc["is_published"]:
        doc["is_published"] = False
    result = await get_collection("packages").insert_one(doc)
    doc["_id"] = result.inserted_id
    return _serialize(doc)


@router.get("/api/admin/packages/{slug}")
async def get_package_api(slug: str, admin: dict = Depends(require_admin)):
    package = await _get_package(slug)
    package["pricing_preview"] = await _build_pricing_preview(package)
    return package


async def _normalize_unit(payload: dict) -> dict | None:
    unit_payload = payload.get("unit")
    if not unit_payload or not unit_payload.get("slug"):
        return None
    product = await get_collection("products").find_one({"slug": unit_payload.get("slug")})
    if not product:
        raise HTTPException(status_code=400, detail="Selected unit product was not found.")
    pricing = product.get("pricing") or {}
    duration_key = unit_payload.get("duration_key") or "price_10h"
    if duration_key not in DURATION_OPTIONS:
        raise HTTPException(status_code=400, detail="Invalid duration.")
    unit_price = _number(pricing.get(duration_key), None)
    if unit_price is None:
        raise HTTPException(status_code=400, detail=f"Selected unit has no {duration_key} price.")
    overtime = _number(unit_payload.get("overtime_per_hour"), _number(pricing.get("overtime_per_hour"), None))
    transport = product.get("transport") or {}
    specs = transport.get("specifications") or {}
    return {
        "source": "products",
        "id": str(product.get("_id")),
        "slug": product.get("slug"),
        "name": product.get("name"),
        "duration_key": duration_key,
        "included_duration_hours": DURATION_OPTIONS[duration_key],
        "capacity": _number(unit_payload.get("capacity"), _number(specs.get("capacity"), _number(specs.get("seats"), None))),
        "snapshot_pricing": {
            "currency": pricing.get("currency") or "IDR",
            "unit_price": unit_price,
            "overtime_per_hour": overtime,
            "overtime_grace_minutes": int(unit_payload.get("overtime_grace_minutes") or 30),
            "overtime_rounding": unit_payload.get("overtime_rounding") or "per_started_hour",
        },
    }


async def _normalize_destinations(payload: dict) -> list[dict]:
    destination_payloads = payload.get("destinations") or []
    normalized = []
    for index, item in enumerate(destination_payloads):
        slug = item.get("slug")
        prop = await get_collection("properties").find_one({"slug": slug})
        if not prop:
            raise HTTPException(status_code=400, detail=f"Destination not found: {slug}")
        coords = ((prop.get("koordinat") or {}).get("coordinates") or item.get("coordinates") or [])
        normalized.append({
            "source": "properties",
            "id": str(prop.get("_id")),
            "slug": prop.get("slug"),
            "name": prop.get("nama_tempat") or prop.get("slug"),
            "coordinates": coords if len(coords) == 2 else [],
            "tipe_produk": prop.get("tipe_produk"),
            "category_id": prop.get("category_id"),
            "region_slug": prop.get("region_slug"),
            "alamat": prop.get("alamat") or {},
            "jalur_wisata": prop.get("jalur_wisata"),
            "ticket_required": item.get("ticket_required") is not False,
            "sort_order": int(item.get("sort_order") or index + 1),
        })
    normalized.sort(key=lambda item: item.get("sort_order") or 0)
    return normalized


async def _validate_publishable(package: dict) -> list[str]:
    errors = []
    if not package.get("unit"):
        errors.append("Select a unit before publishing.")
    if len(package.get("destinations") or []) < 2:
        errors.append("Select at least two destinations before publishing.")
    route = package.get("route") or {}
    if route.get("status") == "blocked" or route.get("blocked_reasons"):
        errors.append("Route has blocked business validation issues.")
    if route.get("status") == "warning" and not route.get("warning_acknowledged"):
        errors.append("Acknowledge route warnings before publishing.")
    if route.get("status") not in {"good", "warning"} or not package.get("is_route_valid"):
        errors.append("Run route validation successfully before publishing.")
    preview = await _build_pricing_preview(package)
    if preview.get("missing_ticket_pricing"):
        errors.append("Ticket pricing is missing for required destinations.")
    copywriting = package.get("copywriting") or {}
    if not (copywriting.get("short_description") or copywriting.get("long_description") or package.get("short_description") or package.get("description")):
        errors.append("Copywriting must include a short or long description before publishing.")
    return errors


@router.patch("/api/admin/packages/{slug}")
async def update_package_api(request: Request, slug: str, admin: dict = Depends(require_admin)):
    existing = await get_collection("packages").find_one({"slug": slug})
    if not existing:
        raise HTTPException(status_code=404, detail="Package not found.")
    payload = await request.json()
    set_data: dict[str, Any] = {"updated_at": _now()}
    for field in ["name", "category_id", "vendor_slug", "short_description", "description", "cover_url"]:
        if field in payload:
            set_data[field] = str(payload.get(field) or "").strip()
    if "package_area" in payload or "route_area" in payload:
        area = str(payload.get("package_area") or payload.get("route_area") or "custom").strip()
        if area not in PACKAGE_AREAS:
            raise HTTPException(status_code=400, detail="Invalid package area.")
        set_data["package_area"] = area
        set_data["route_area"] = area
    if "is_popular" in payload:
        set_data["is_popular"] = bool(payload.get("is_popular"))
    if "is_route_valid" in payload:
        route_status = (existing.get("route") or {}).get("status")
        if bool(payload.get("is_route_valid")) and route_status not in {"good", "warning"}:
            raise HTTPException(status_code=400, detail="Route cannot be marked valid before a successful route check.")
        set_data["is_route_valid"] = bool(payload.get("is_route_valid"))
        if bool(payload.get("is_route_valid")) and route_status == "warning":
            set_data["route.warning_acknowledged"] = True
            set_data["route.warning_acknowledged_at"] = _now()
    if "unit" in payload:
        unit = await _normalize_unit(payload)
        set_data["unit"] = unit
        if unit:
            set_data["participants_rule"] = {"min_pax": 1, "max_pax": unit.get("capacity")}
            set_data["overtime_policy"] = {
                "included_duration_hours": unit.get("included_duration_hours"),
                "overtime_per_hour": (unit.get("snapshot_pricing") or {}).get("overtime_per_hour"),
                "grace_minutes": (unit.get("snapshot_pricing") or {}).get("overtime_grace_minutes") or 30,
                "rounding": (unit.get("snapshot_pricing") or {}).get("overtime_rounding") or "per_started_hour",
                "note": f"Overtime will only be charged if the trip exceeds the included {unit.get('included_duration_hours')}-hour duration.",
            }
    if "destinations" in payload:
        set_data["destinations"] = await _normalize_destinations(payload)
    if "includes" in payload:
        set_data["includes"] = [str(item).strip() for item in (payload.get("includes") or []) if str(item).strip()]
    if "excludes" in payload:
        set_data["excludes"] = [str(item).strip() for item in (payload.get("excludes") or []) if str(item).strip()]
    if "conditions" in payload:
        set_data["conditions"] = [str(item).strip() for item in (payload.get("conditions") or []) if str(item).strip()]

    merged = {**existing, **set_data}
    if "is_published" in payload:
        publish = bool(payload.get("is_published"))
        if publish:
            errors = await _validate_publishable(merged)
            if errors:
                raise HTTPException(status_code=400, detail=" ".join(errors))
        set_data["is_published"] = publish

    merged = {**existing, **set_data}
    set_data["pricing_preview"] = await _build_pricing_preview(merged)
    await get_collection("packages").update_one({"slug": slug}, {"$set": set_data})
    return await get_package_api(slug, admin)


@router.post("/api/admin/packages/{slug}/check-route")
async def check_package_route_api(request: Request, slug: str, admin: dict = Depends(require_admin)):
    logger.info("[Package Route] check-route requested: slug=%s", slug)
    print(f"[Package Route] check-route requested: slug={slug}", flush=True)
    package = await get_collection("packages").find_one({"slug": slug})
    if not package:
        logger.warning("[Package Route] package not found: slug=%s", slug)
        print(f"[Package Route] package not found: slug={slug}", flush=True)
        raise HTTPException(status_code=404, detail="Package not found.")
    payload = await request.json()
    logger.info("[Package Route] payload: slug=%s payload=%s", slug, _serialize(payload))
    print(f"[Package Route] payload: slug={slug} payload={_serialize(payload)}", flush=True)
    destinations = await _normalize_destinations({"destinations": payload.get("destinations") or package.get("destinations") or []})
    logger.info(
        "[Package Route] normalized destinations: slug=%s count=%s slugs=%s",
        slug,
        len(destinations),
        [destination.get("slug") for destination in destinations],
    )
    print(
        f"[Package Route] normalized destinations: slug={slug} count={len(destinations)} "
        f"slugs={[destination.get('slug') for destination in destinations]}",
        flush=True,
    )
    if len(destinations) < 2:
        logger.warning("[Package Route] blocked before Mapbox: slug=%s reason=less_than_two_destinations", slug)
        print(f"[Package Route] blocked before Mapbox: slug={slug} reason=less_than_two_destinations", flush=True)
        raise HTTPException(status_code=400, detail="At least two destinations are required.")
    unit = package.get("unit") or {}
    duration_key = payload.get("duration_key") or unit.get("duration_key") or "price_10h"
    included_hours = DURATION_OPTIONS.get(duration_key) or unit.get("included_duration_hours")
    logger.info(
        "[Package Route] duration selected: slug=%s duration_key=%s included_hours=%s",
        slug,
        duration_key,
        included_hours,
    )
    print(
        f"[Package Route] duration selected: slug={slug} duration_key={duration_key} included_hours={included_hours}",
        flush=True,
    )
    if not included_hours:
        logger.warning("[Package Route] blocked before Mapbox: slug=%s reason=no_duration", slug)
        print(f"[Package Route] blocked before Mapbox: slug={slug} reason=no_duration", flush=True)
        raise HTTPException(status_code=400, detail="Select a unit duration before checking route.")
    route = await _call_mapbox(destinations, int(included_hours))
    package_for_validation = {**package, "package_area": package.get("package_area") or package.get("route_area") or _infer_package_area(package)}
    route = await _apply_business_validation(package_for_validation, route, destinations, int(included_hours))
    logger.info(
        "[Package Route] Mapbox result: slug=%s status=%s distance_km=%s duration_minutes=%s optimized_order=%s warnings=%s",
        slug,
        route.get("status"),
        route.get("estimated_distance_km"),
        route.get("estimated_duration_minutes"),
        route.get("optimized_order"),
        route.get("warning_messages"),
    )
    print(
        f"[Package Route] Mapbox result: slug={slug} status={route.get('status')} "
        f"distance_km={route.get('estimated_distance_km')} duration_minutes={route.get('estimated_duration_minutes')} "
        f"optimized_order={route.get('optimized_order')} warnings={route.get('warning_messages')}",
        flush=True,
    )
    print(
        f"[Package Route] business validation: slug={slug} "
        f"blocked={route.get('blocked_reasons')} details={route.get('business_validation')}",
        flush=True,
    )
    update = {
        "destinations": destinations,
        "route": route,
        "package_area": route.get("business_validation", {}).get("package_area") or package.get("package_area") or "custom",
        "route_area": route.get("business_validation", {}).get("package_area") or package.get("route_area") or "custom",
        "is_route_valid": route["status"] == "good",
        "updated_at": _now(),
    }
    await get_collection("packages").update_one({"slug": slug}, {"$set": update})
    logger.info(
        "[Package Route] saved route result: slug=%s is_route_valid=%s",
        slug,
        update["is_route_valid"],
    )
    print(f"[Package Route] saved route result: slug={slug} is_route_valid={update['is_route_valid']}", flush=True)
    return _serialize(route)


@router.get("/api/admin/packages/{slug}/pricing-preview")
async def package_pricing_preview_api(slug: str, admin: dict = Depends(require_admin)):
    package = await get_collection("packages").find_one({"slug": slug})
    if not package:
        raise HTTPException(status_code=404, detail="Package not found.")
    preview = await _build_pricing_preview(package)
    await get_collection("packages").update_one({"slug": slug}, {"$set": {"pricing_preview": preview, "updated_at": _now()}})
    return preview


@router.post("/api/admin/packages/{slug}/generate-copywriting")
async def generate_package_copywriting_api(slug: str, admin: dict = Depends(require_admin)):
    package = await get_collection("packages").find_one({"slug": slug})
    if not package:
        raise HTTPException(status_code=404, detail="Package not found.")
    api_key = (settings.GEMINI_API_KEY or settings.GENAI_API_KEY or "").strip()
    if not api_key:
        raise HTTPException(status_code=400, detail="Gemini API key is not configured.")

    destination_docs = []
    for destination in package.get("destinations") or []:
        prop = await get_collection("properties").find_one({"slug": destination.get("slug")})
        if prop:
            destination_docs.append(_serialize({
                "nama_tempat": prop.get("nama_tempat"),
                "alamat": prop.get("alamat"),
                "meta_data": prop.get("meta_data"),
                "konten_halaman_website": prop.get("konten_halaman_website"),
                "faqs": prop.get("faqs"),
                "jalur_wisata": prop.get("jalur_wisata"),
            }))
    prompt = {
        "instruction": "Write in English. Do not invent prices, opening hours, or facilities. Use only selected destinations and available package data. Mention overtime only as policy note, not as included price. Make the copy premium, natural, helpful, and SEO-friendly. Return JSON only.",
        "package": _serialize(package),
        "pricing_preview": await _build_pricing_preview(package),
        "destinations_content": destination_docs,
        "schema": {"seo_title": "", "seo_description": "", "short_description": "", "long_description": "", "highlights": [], "itinerary": [{"order": 1, "title": "", "description": ""}], "faqs": [{"question": "", "answer": ""}]},
    }
    model = settings.GEMINI_MODEL or "gemini-2.5-flash"
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    async with httpx.AsyncClient(timeout=60) as client:
        response = await client.post(
            url,
            params={"key": api_key},
            json={
                "contents": [{"parts": [{"text": json.dumps(prompt)}]}],
                "generationConfig": {"response_mime_type": "application/json"},
            },
        )
    if response.status_code >= 400:
        raise HTTPException(status_code=400, detail=f"Gemini request failed: {response.text[:240]}")
    data = response.json()
    text = (((data.get("candidates") or [{}])[0].get("content") or {}).get("parts") or [{}])[0].get("text") or "{}"
    text = text.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    try:
        copywriting = json.loads(text)
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="Gemini did not return valid JSON.")
    await get_collection("packages").update_one({"slug": slug}, {"$set": {"copywriting": copywriting, "updated_at": _now()}})
    return copywriting


@router.patch("/api/admin/packages/{slug}/copywriting")
async def update_package_copywriting_api(request: Request, slug: str, admin: dict = Depends(require_admin)):
    package = await get_collection("packages").find_one({"slug": slug})
    if not package:
        raise HTTPException(status_code=404, detail="Package not found.")
    payload = await request.json()
    set_data = {"copywriting": payload.get("copywriting") or payload, "updated_at": _now()}
    if payload.get("copy_short_description"):
        set_data["short_description"] = (set_data["copywriting"] or {}).get("short_description", "")
    if payload.get("copy_long_description"):
        set_data["description"] = (set_data["copywriting"] or {}).get("long_description", "")
    await get_collection("packages").update_one({"slug": slug}, {"$set": set_data})
    return await get_package_api(slug, admin)
