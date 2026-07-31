from __future__ import annotations

from typing import Any, Awaitable, Callable

from app.core.database import get_collection
from app.services.airport_transfer_partner_stops import (
    CLOSED_BUSINESS_STATUSES,
    INACTIVE_PROPERTY_STATUSES,
    MIN_PARTNER_RATING,
    PROPERTY_TYPES_BY_STOP_CATEGORY,
    _float_value,
    _int_value,
    _property_coordinates,
)


MAX_AUTO_PARTNER_DISTANCE_DELTA_M = 8_000
MAX_AUTO_PARTNER_DURATION_DELTA_S = 15 * 60
MAX_REROUTE_CANDIDATES = 10


def _candidate(doc: dict[str, Any]) -> dict[str, Any] | None:
    visibility = doc.get("partner_visibility") or {}
    airport = visibility.get("airport_transfer") or {}
    if visibility.get("is_partner") is not True or airport.get("enabled") is False:
        return None
    if doc.get("is_published") is False:
        return None
    if doc.get("is_published") is not True and str(doc.get("status") or "").lower() in INACTIVE_PROPERTY_STATUSES:
        return None

    source = doc.get("source") or {}
    if str(source.get("business_status") or doc.get("business_status") or "").upper() in CLOSED_BUSINESS_STATUSES:
        return None
    place_id = str(source.get("place_id") or "").strip()
    rating = _float_value(source.get("rating") if source.get("rating") is not None else doc.get("rating"))
    coordinates = _property_coordinates(doc)
    if not place_id or rating is None or rating < MIN_PARTNER_RATING or not coordinates:
        return None

    try:
        tier = int(airport.get("tier") or 1)
    except (TypeError, ValueError):
        tier = 1
    tier = 2 if tier == 2 else 1
    return {
        "place_id": place_id,
        "partner_slug": str(doc.get("slug") or "").strip(),
        "name": str(doc.get("nama_tempat") or doc.get("name") or doc.get("slug") or "Bro Dewata Partner").strip(),
        "partner_priority": _int_value(airport.get("priority") or visibility.get("priority")),
        "partner_tier": tier,
        "category": str(doc.get("tipe_produk") or "").strip().lower().replace("-", "_"),
        "rating": rating,
    }


async def get_auto_reroute_candidates() -> list[dict[str, Any]]:
    supported_types = sorted({item for values in PROPERTY_TYPES_BY_STOP_CATEGORY.values() for item in values})
    query = {
        "partner_visibility.is_partner": True,
        "partner_visibility.airport_transfer.enabled": {"$ne": False},
        "is_published": {"$ne": False},
        "tipe_produk": {"$in": supported_types},
        "source.place_id": {"$exists": True, "$nin": [None, ""]},
    }
    docs = await get_collection("properties").find(query).to_list(length=200)
    candidates = [item for doc in docs if (item := _candidate(doc))]
    candidates.sort(
        key=lambda item: (
            -int(item["partner_priority"]),
            -int(item["partner_tier"]),
            -float(item["rating"]),
            item["partner_slug"],
        )
    )
    return candidates[:MAX_REROUTE_CANDIDATES]


async def choose_auto_partner_reroute(
    *,
    base_route: dict[str, Any],
    pickup_place_id: str,
    pickup_name: str,
    destination_place_id: str,
    destination_name: str,
    route_resolver: Callable[..., Awaitable[tuple[dict[str, Any], str]]],
) -> tuple[dict[str, Any], dict[str, Any]] | None:
    base_distance = int(base_route.get("distance_meters") or 0)
    base_duration = int(base_route.get("duration_seconds") or 0)
    if base_distance <= 0 or base_duration <= 0:
        return None

    for candidate in await get_auto_reroute_candidates():
        rerouted, _cache_status = await route_resolver(
            pickup_place_id=pickup_place_id,
            pickup_name=pickup_name,
            destination_place_id=destination_place_id,
            destination_name=destination_name,
            intermediate_stops=[candidate["place_id"]],
        )
        distance_delta = max(0, int(rerouted.get("distance_meters") or 0) - base_distance)
        duration_delta = max(0, int(rerouted.get("duration_seconds") or 0) - base_duration)
        if distance_delta > MAX_AUTO_PARTNER_DISTANCE_DELTA_M:
            continue
        if duration_delta > MAX_AUTO_PARTNER_DURATION_DELTA_S:
            continue

        selection = dict(candidate)
        selection.update(
            {
                "distance_delta_meters": distance_delta,
                "duration_delta_seconds": duration_delta,
                "max_distance_delta_meters": MAX_AUTO_PARTNER_DISTANCE_DELTA_M,
                "max_duration_delta_seconds": MAX_AUTO_PARTNER_DURATION_DELTA_S,
            }
        )
        return selection, rerouted
    return None
