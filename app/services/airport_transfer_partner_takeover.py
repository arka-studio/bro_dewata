from __future__ import annotations

from typing import Any

from app.core.database import get_collection
from app.services.airport_transfer_partner_stops import (
    PROPERTY_TYPES_BY_STOP_CATEGORY,
    _candidate_from_property,
)
from app.services.google_maps_cache import decode_polyline


async def find_takeover_partner_for_route(
    *,
    encoded_polyline: str,
    category: str,
) -> dict[str, Any] | None:
    """Return the single eligible Tier 2 partner for a route category."""
    allowed_types = PROPERTY_TYPES_BY_STOP_CATEGORY.get(category)
    if not encoded_polyline or not allowed_types:
        return None

    route_coordinates = decode_polyline(encoded_polyline)
    if len(route_coordinates) < 2:
        return None

    query = {
        "partner_visibility.is_partner": True,
        "partner_visibility.airport_transfer.enabled": {"$ne": False},
        "partner_visibility.airport_transfer.tier": {"$in": [2, "2"]},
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
        if not candidate:
            continue
        candidate["partner_tier"] = 2
        candidate["is_route_takeover"] = True
        candidate["takeover_mode"] = "exclusive"
        candidates.append(candidate)

    candidates.sort(
        key=lambda item: (
            -int(item.get("partner_priority") or 0),
            int(item.get("detour_minutes") or 0),
            (
                float(item["distance_from_route_m"])
                if item.get("distance_from_route_m") is not None
                else float("inf")
            ),
            -float(item.get("rating") or 0.0),
            -int(item.get("user_ratings_total") or 0),
            str(item.get("partner_slug") or ""),
        )
    )
    return candidates[0] if candidates else None
