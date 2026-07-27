from __future__ import annotations

import logging
import math
import re
from typing import Any

from app.core.database import get_collection
from app.services.google_maps_cache import calculate_haversine_distance, decode_polyline

logger = logging.getLogger(__name__)

PROPERTY_TYPES_BY_STOP_CATEGORY: dict[str, tuple[str, ...]] = {
    "restaurant": ("restaurant",),
    "coffee_shop": ("cafe", "coffee_shop"),
    "convenience_store": ("convenience_store",),
    "pharmacy": ("pharmacy",),
    "atm": ("atm",),
    "mini_market": ("mini_market", "supermarket"),
}

CLOSED_BUSINESS_STATUSES = {"CLOSED", "CLOSED_PERMANENTLY"}
INACTIVE_PROPERTY_STATUSES = {"draft", "hidden", "archived", "deleted"}
MIN_PARTNER_RATING = 4.0
MIN_ROUTE_PROGRESS = 0.10
MAX_ROUTE_PROGRESS = 0.90
MAX_DISTANCE_FROM_ROUTE_M = 2_000.0
MAX_PARTNERS_PER_CATEGORY = 2
MAX_MERGED_RESULTS = 12


def _float_value(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _int_value(value: Any) -> int:
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


def _normalized_type(value: Any) -> str:
    return str(value or "").strip().lower().replace("-", "_").replace(" ", "_")


def _normalized_name(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(value or "").lower()).strip()


def _property_coordinates(doc: dict[str, Any]) -> tuple[float, float] | None:
    candidates = [
        (doc.get("location") or {}).get("coordinates"),
        doc.get("coordinates"),
        (doc.get("koordinat") or {}).get("coordinates"),
    ]
    for candidate in candidates:
        if not isinstance(candidate, (list, tuple)) or len(candidate) != 2:
            continue
        longitude = _float_value(candidate[0])
        latitude = _float_value(candidate[1])
        if longitude is None or latitude is None:
            continue
        if -180 <= longitude <= 180 and -90 <= latitude <= 90:
            return latitude, longitude
    return None


def _segment_projection(
    point: tuple[float, float],
    start: tuple[float, float],
    end: tuple[float, float],
) -> tuple[float, float]:
    """Return (distance_meters, segment_fraction) using a local planar projection."""
    ref_lat = math.radians((point[0] + start[0] + end[0]) / 3.0)
    meters_per_lng = 111_320.0 * max(0.01, math.cos(ref_lat))
    meters_per_lat = 110_540.0

    point_x = (point[1] - start[1]) * meters_per_lng
    point_y = (point[0] - start[0]) * meters_per_lat
    end_x = (end[1] - start[1]) * meters_per_lng
    end_y = (end[0] - start[0]) * meters_per_lat

    segment_length_sq = end_x * end_x + end_y * end_y
    if segment_length_sq <= 0:
        return math.hypot(point_x, point_y), 0.0

    fraction = (point_x * end_x + point_y * end_y) / segment_length_sq
    fraction = max(0.0, min(1.0, fraction))
    nearest_x = end_x * fraction
    nearest_y = end_y * fraction
    return math.hypot(point_x - nearest_x, point_y - nearest_y), fraction


def route_metrics_for_point(
    point: tuple[float, float],
    route_coordinates: list[tuple[float, float]],
) -> tuple[float, float]:
    """Return (route_progress, distance_from_route_meters) for a point."""
    if len(route_coordinates) < 2:
        return 0.0, float("inf")

    cumulative = [0.0]
    total_distance = 0.0
    for index in range(1, len(route_coordinates)):
        total_distance += calculate_haversine_distance(
            route_coordinates[index - 1],
            route_coordinates[index],
        )
        cumulative.append(total_distance)

    if total_distance <= 0:
        return 0.0, float("inf")

    best_distance = float("inf")
    best_progress = 0.0
    for index in range(1, len(route_coordinates)):
        start = route_coordinates[index - 1]
        end = route_coordinates[index]
        distance, fraction = _segment_projection(point, start, end)
        if distance >= best_distance:
            continue

        segment_distance = cumulative[index] - cumulative[index - 1]
        progress_distance = cumulative[index - 1] + segment_distance * fraction
        best_distance = distance
        best_progress = progress_distance / total_distance

    return best_progress, best_distance


def _partner_priority(doc: dict[str, Any]) -> int:
    visibility = doc.get("partner_visibility") or {}
    airport_transfer = visibility.get("airport_transfer") or {}
    return _int_value(airport_transfer.get("priority") or visibility.get("priority"))


def _partner_enabled(doc: dict[str, Any]) -> bool:
    visibility = doc.get("partner_visibility") or {}
    airport_transfer = visibility.get("airport_transfer") or {}
    return visibility.get("is_partner") is True and airport_transfer.get("enabled") is not False


def _candidate_from_property(
    doc: dict[str, Any],
    *,
    category: str,
    route_coordinates: list[tuple[float, float]],
) -> dict[str, Any] | None:
    allowed_types = PROPERTY_TYPES_BY_STOP_CATEGORY.get(category, ())
    property_type = _normalized_type(doc.get("tipe_produk") or doc.get("category_id"))
    if not allowed_types or property_type not in allowed_types:
        return None
    if not _partner_enabled(doc):
        return None

    # `is_published` is the canonical visibility flag used by the public site.
    # Older records can still carry a stale legacy `status` value such as
    # `draft`, so only fall back to `status` when `is_published` is absent.
    is_published = doc.get("is_published")
    if is_published is False:
        return None

    property_status = str(doc.get("status") or "").strip().lower()
    if is_published is not True and property_status in INACTIVE_PROPERTY_STATUSES:
        return None

    source = doc.get("source") or {}
    business_status = str(source.get("business_status") or doc.get("business_status") or "").strip().upper()
    if business_status in CLOSED_BUSINESS_STATUSES:
        return None

    place_id = str(source.get("place_id") or "").strip()
    if not place_id:
        return None

    coordinates = _property_coordinates(doc)
    if not coordinates:
        return None

    rating = _float_value(source.get("rating") if source.get("rating") is not None else doc.get("rating"))
    if rating is None or rating < MIN_PARTNER_RATING:
        return None

    route_progress, distance_from_route_m = route_metrics_for_point(coordinates, route_coordinates)
    if not (MIN_ROUTE_PROGRESS <= route_progress <= MAX_ROUTE_PROGRESS):
        return None
    if distance_from_route_m > MAX_DISTANCE_FROM_ROUTE_M:
        return None

    detour_distance_meters = int(distance_from_route_m * 2)
    detour_minutes = max(0, int(detour_distance_meters / 8.33 / 60))
    address = str((doc.get("alamat") or {}).get("alamat_lengkap") or "").strip()
    reviews = _int_value(source.get("user_ratings_total") or doc.get("user_ratings_total") or doc.get("reviews"))

    return {
        "place_id": place_id,
        "name": str(doc.get("nama_tempat") or doc.get("name") or doc.get("slug") or "Bro Dewata Partner").strip(),
        "category": category,
        "lat": coordinates[0],
        "lng": coordinates[1],
        "rating": rating,
        "user_ratings_total": reviews,
        "address": address,
        "route_progress": round(route_progress, 4),
        "route_progress_percent": int(route_progress * 100),
        "detour_minutes": detour_minutes,
        "detour_km": detour_distance_meters / 1000.0,
        "distance_from_route_m": round(distance_from_route_m, 1),
        "location": {
            "type": "Point",
            "coordinates": [coordinates[1], coordinates[0]],
        },
        "detour_duration_seconds": detour_minutes * 60,
        "detour_duration_text": f"+{detour_minutes} min",
        "detour_distance_meters": detour_distance_meters,
        "dev_fallback": False,
        "is_partner": True,
        "partner_slug": str(doc.get("slug") or "").strip(),
        "partner_priority": _partner_priority(doc),
        "source": "brodewata_partner",
    }


async def find_partner_stops_for_route(
    *,
    encoded_polyline: str,
    category: str,
) -> list[dict[str, Any]]:
    allowed_types = PROPERTY_TYPES_BY_STOP_CATEGORY.get(category)
    if not encoded_polyline or not allowed_types:
        return []

    route_coordinates = decode_polyline(encoded_polyline)
    if len(route_coordinates) < 2:
        return []

    query = {
        "partner_visibility.is_partner": True,
        "is_published": {"$ne": False},
        "tipe_produk": {"$in": list(allowed_types)},
        "source.place_id": {"$exists": True, "$nin": [None, ""]},
    }
    projection = {
        "_id": 0,
        "slug": 1,
        "nama_tempat": 1,
        "name": 1,
        "tipe_produk": 1,
        "category_id": 1,
        "status": 1,
        "is_published": 1,
        "location": 1,
        "coordinates": 1,
        "koordinat": 1,
        "alamat.alamat_lengkap": 1,
        "source.place_id": 1,
        "source.rating": 1,
        "source.user_ratings_total": 1,
        "source.business_status": 1,
        "rating": 1,
        "reviews": 1,
        "business_status": 1,
        "partner_visibility": 1,
    }

    docs = await get_collection("properties").find(query, projection).to_list(length=200)
    candidates: list[dict[str, Any]] = []
    for doc in docs:
        candidate = _candidate_from_property(
            doc,
            category=category,
            route_coordinates=route_coordinates,
        )
        if candidate:
            candidates.append(candidate)

    candidates.sort(
        key=lambda item: (
            -int(item.get("partner_priority") or 0),
            int(item.get("detour_minutes") or 0),
            float(item.get("distance_from_route_m") or float("inf")),
            -float(item.get("rating") or 0.0),
            -int(item.get("user_ratings_total") or 0),
        )
    )
    return candidates[:MAX_PARTNERS_PER_CATEGORY]


def merge_partner_and_google_stops(
    partner_stops: list[dict[str, Any]],
    google_stops: list[dict[str, Any]],
    *,
    max_partner_cards: int = MAX_PARTNERS_PER_CATEGORY,
    max_results: int = MAX_MERGED_RESULTS,
) -> list[dict[str, Any]]:
    """Put eligible partners first while preserving organic behavior when none exist."""
    if not partner_stops:
        return google_stops

    selected_partners = partner_stops[: max(0, max_partner_cards)]
    partner_place_ids = {
        str(item.get("place_id") or "").strip()
        for item in selected_partners
        if str(item.get("place_id") or "").strip()
    }
    partner_names = {
        _normalized_name(item.get("name"))
        for item in selected_partners
        if _normalized_name(item.get("name"))
    }

    organic: list[dict[str, Any]] = []
    for item in google_stops:
        place_id = str(item.get("place_id") or "").strip()
        name = _normalized_name(item.get("name"))
        if place_id and place_id in partner_place_ids:
            continue
        if name and name in partner_names:
            continue
        organic.append(item)

    return (selected_partners + organic)[: max(0, max_results)]
