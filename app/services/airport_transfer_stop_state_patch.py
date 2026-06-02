import asyncio
import importlib
import logging
import sys
import threading
from datetime import datetime, timedelta

import httpx

from app.core.config import settings
from app.core.database import get_collection
from app.services.google_maps_cache import (
    MOCK_PLACES,
    calculate_haversine_distance,
    decode_polyline,
    get_minimum_distance_to_polyline,
)

logger = logging.getLogger(__name__)

BALANCED_STOP_SEARCH_VERSION = 6
ROUTE_PROGRESS_TARGETS = (0.20, 0.35, 0.50, 0.65, 0.80)
MIN_ROUTE_PROGRESS = 0.12
MAX_ROUTE_PROGRESS = 0.92
NEARBY_RADIUS_M = 1200
MAX_STOP_RESULTS = 12

CATEGORY_DISTANCE_LIMITS_M = {
    "restaurant": 100.0,
    "coffee_shop": 200.0,
    "convenience_store": 300.0,
    "pharmacy": 300.0,
    "atm": 500.0,
    "mini_market": 300.0,
}
DEFAULT_DISTANCE_LIMIT_M = 200.0
CONVENIENCE_STORE_ALLOWED_BRANDS = (
    "mini mart",
    "minimart",
    "indomaret",
    "alfamart",
    "circle k",
)
AIRPORT_LOCKED_SENTINEL = "airport_locked"
NGURAH_RAI_AIRPORT_PLACE_ID = "ChIJM2khUBZE0i0RH8x73W3acd8"
NGURAH_RAI_AIRPORT_LABEL = "I Gusti Ngurah Rai International Airport (DPS Airport, Bali)"
_PATCH_DELAY_SECONDS = 0.05
_PATCH_MAX_ATTEMPTS = 40


def patch_airport_transfer_search_service(AirportTransferSearchService, GoogleMapsCacheService):
    if not getattr(GoogleMapsCacheService, "_airport_locked_route_patch_applied", False):
        original_get_route = GoogleMapsCacheService.get_route

        async def get_route_with_real_airport_place_id(
            pickup_place_id: str,
            pickup_name: str,
            destination_place_id: str,
            destination_name: str,
            intermediate_stops: list[str] | None = None,
        ):
            pickup_place_id, pickup_name = _normalize_airport_place(pickup_place_id, pickup_name)
            destination_place_id, destination_name = _normalize_airport_place(destination_place_id, destination_name)
            return await original_get_route(
                pickup_place_id=pickup_place_id,
                pickup_name=pickup_name,
                destination_place_id=destination_place_id,
                destination_name=destination_name,
                intermediate_stops=intermediate_stops,
            )

        GoogleMapsCacheService.get_route = staticmethod(get_route_with_real_airport_place_id)
        GoogleMapsCacheService._airport_locked_route_patch_applied = True
        logger.info("Airport transfer route patch applied: airport_locked normalized globally")

    if not getattr(GoogleMapsCacheService, "_balanced_route_stop_search_patch_applied", False):
        GoogleMapsCacheService.search_along_route = staticmethod(search_along_route_balanced)
        GoogleMapsCacheService._balanced_route_stop_search_patch_applied = True
        logger.info(
            "Airport transfer balanced stop search applied: targets=%s limits=%s",
            ROUTE_PROGRESS_TARGETS,
            CATEGORY_DISTANCE_LIMITS_M,
        )

    if getattr(AirportTransferSearchService, "_stable_stop_catalog_patch_applied", False):
        return

    original_perform_search = AirportTransferSearchService.perform_search

    async def perform_search_with_stable_stop_catalog(
        transfer_type: str,
        pickup_place_id: str,
        pickup_name: str,
        destination_place_id: str,
        destination_name: str,
        date: str,
        time: str,
        adults: int,
        luggage: int,
        selected_stop_place_ids: list[str] = None,
    ) -> dict:
        selected_stop_ids = selected_stop_place_ids or []

        selected_response = await original_perform_search(
            transfer_type=transfer_type,
            pickup_place_id=pickup_place_id,
            pickup_name=pickup_name,
            destination_place_id=destination_place_id,
            destination_name=destination_name,
            date=date,
            time=time,
            adults=adults,
            luggage=luggage,
            selected_stop_place_ids=selected_stop_ids,
        )

        if not selected_stop_ids:
            _filter_stop_response(selected_response)
            return selected_response

        base_response = await original_perform_search(
            transfer_type=transfer_type,
            pickup_place_id=pickup_place_id,
            pickup_name=pickup_name,
            destination_place_id=destination_place_id,
            destination_name=destination_name,
            date=date,
            time=time,
            adults=adults,
            luggage=luggage,
            selected_stop_place_ids=[],
        )

        _filter_stop_response(base_response, keep_place_ids=selected_stop_ids)
        selected_response["optional_stops"] = base_response.get("optional_stops", {})
        selected_response["search_failures"] = base_response.get("search_failures", {})
        selected_response.setdefault("cache_status", {})["stops"] = base_response.get("cache_status", {}).get("stops", "miss")
        selected_response["stop_catalog_source"] = "base_route_without_selected_stops"

        return selected_response

    AirportTransferSearchService.perform_search = staticmethod(perform_search_with_stable_stop_catalog)
    AirportTransferSearchService._stable_stop_catalog_patch_applied = True
    logger.info("Airport transfer stop catalog patch applied: stable carousel with balanced route suggestions")


async def search_along_route_balanced(route_hash: str, encoded_polyline: str, category: str) -> tuple[dict, str]:
    col = get_collection("google_route_stop_cache")
    cached = await col.find_one({
        "route_hash": route_hash,
        "category": category,
        "stop_search_version": BALANCED_STOP_SEARCH_VERSION,
    })
    if cached:
        return cached, "hit"

    decoded_coords = decode_polyline(encoded_polyline)
    if not decoded_coords:
        return _build_stop_doc(route_hash, category, [], True, False, []), "miss"

    cumulative, route_total_distance = _route_cumulative_distances(decoded_coords)
    sampled_points = _unique_points([
        _point_at_route_progress(decoded_coords, cumulative, route_total_distance, progress)
        for progress in ROUTE_PROGRESS_TARGETS
    ])

    candidate_places = await _search_google_places_for_route_points(
        sampled_points=sampled_points,
        category=category,
        decoded_coords=decoded_coords,
        cumulative=cumulative,
        route_total_distance=route_total_distance,
    )

    dev_fallback = False
    search_failed = False
    if not candidate_places:
        if settings.APP_ENV == "development" or settings.DEBUG:
            dev_fallback = True
            candidate_places = _mock_places_for_route(category, route_hash, sampled_points, decoded_coords, cumulative, route_total_distance)
        else:
            search_failed = True

    selected_places = _select_balanced_route_places(candidate_places)
    stop_doc = _build_stop_doc(route_hash, category, selected_places, search_failed, dev_fallback, sampled_points)

    try:
        await col.update_one(
            {"route_hash": route_hash, "category": category, "stop_search_version": BALANCED_STOP_SEARCH_VERSION},
            {"$set": stop_doc},
            upsert=True,
        )
    except Exception as exc:
        logger.error("Failed to save balanced route stop cache: %s", exc)

    return stop_doc, "miss"


async def _search_google_places_for_route_points(sampled_points, category, decoded_coords, cumulative, route_total_distance):
    if not settings.GOOGLE_MAPS_API_KEY:
        return []

    type_map = {
        "restaurant": "restaurant",
        "coffee_shop": "cafe",
        "convenience_store": "convenience_store",
        "pharmacy": "pharmacy",
        "atm": "atm",
        "mini_market": "supermarket",
    }
    place_type = type_map.get(category, "restaurant")

    try:
        async with httpx.AsyncClient() as client:
            results_lists = await asyncio.gather(*[
                _fetch_nearby_stop_places(client, point[0], point[1], place_type, settings.GOOGLE_MAPS_API_KEY)
                for point in sampled_points
            ])
    except Exception as exc:
        logger.error("Balanced route Places search failed: %s", exc)
        return []

    seen_place_ids = set()
    candidate_places = []
    for results in results_lists:
        for place in results:
            place_id = place.get("place_id")
            if not place_id or place_id in seen_place_ids:
                continue
            seen_place_ids.add(place_id)

            location = (place.get("geometry") or {}).get("location") or {}
            lat = location.get("lat")
            lng = location.get("lng")
            if lat is None or lng is None:
                continue

            lat, lng = float(lat), float(lng)
            route_progress, approx_distance_from_route_m = _nearest_route_progress(
                (lat, lng), decoded_coords, cumulative, route_total_distance
            )
            distance_from_route_m = min(
                approx_distance_from_route_m,
                get_minimum_distance_to_polyline((lat, lng), decoded_coords),
            )
            candidate = _build_place_candidate(place, category, lat, lng, route_progress, distance_from_route_m, False)
            if _place_allowed(candidate, category, set()):
                candidate_places.append(candidate)

    return candidate_places


async def _fetch_nearby_stop_places(client, lat, lng, place_type, key):
    try:
        resp = await client.get(
            "https://maps.googleapis.com/maps/api/place/nearbysearch/json",
            params={"location": f"{lat},{lng}", "radius": NEARBY_RADIUS_M, "type": place_type, "key": key},
            timeout=6.0,
        )
        if resp.status_code == 200:
            return resp.json().get("results", [])
    except Exception as exc:
        logger.error("Nearby Search failed for %s near %s,%s: %s", place_type, lat, lng, exc)
    return []


def _build_place_candidate(place, category, lat, lng, route_progress, distance_from_route_m, dev_fallback):
    detour_distance_meters = int(distance_from_route_m * 2)
    detour_minutes = max(0, int(detour_distance_meters / 8.33 / 60))
    return {
        "place_id": place.get("place_id"),
        "name": place.get("name", "Bali Detour"),
        "category": category,
        "lat": lat,
        "lng": lng,
        "rating": place.get("rating", 4.5),
        "user_ratings_total": place.get("user_ratings_total", place.get("user_rating_count", 10)),
        "address": place.get("vicinity", place.get("formatted_address", "")),
        "route_progress": round(route_progress, 4),
        "route_progress_percent": int(route_progress * 100),
        "route_segment": _nearest_target_progress(route_progress),
        "detour_minutes": detour_minutes,
        "detour_km": detour_distance_meters / 1000.0,
        "distance_from_route_m": distance_from_route_m,
        "location": {"type": "Point", "coordinates": [lng, lat]},
        "detour_duration_seconds": detour_minutes * 60,
        "detour_duration_text": f"+{detour_minutes} min",
        "detour_distance_meters": detour_distance_meters,
        "dev_fallback": dev_fallback,
    }


def _mock_places_for_route(category, route_hash, sampled_points, decoded_coords, cumulative, route_total_distance):
    mock_pool = MOCK_PLACES.get(category, MOCK_PLACES["restaurant"])
    fallback_base_points = sampled_points or [decoded_coords[len(decoded_coords) // 2]]
    candidates = []
    for idx, item in enumerate(mock_pool):
        base_coords = fallback_base_points[idx % len(fallback_base_points)]
        lat = base_coords[0] + item["lat_offset"]
        lng = base_coords[1] + item["lng_offset"]
        route_progress, distance_from_route_m = _nearest_route_progress((lat, lng), decoded_coords, cumulative, route_total_distance)
        candidate = _build_place_candidate(
            {
                "place_id": f"mock_{category}_{route_hash[:6]}_{idx}",
                "name": item["name"],
                "rating": item["rating"],
                "user_rating_count": item["user_rating_count"],
                "formatted_address": item["formatted_address"],
            },
            category,
            lat,
            lng,
            route_progress,
            distance_from_route_m,
            True,
        )
        if _place_allowed(candidate, category, set()):
            candidates.append(candidate)
    return candidates


def _select_balanced_route_places(candidate_places):
    if not candidate_places:
        return []

    buckets = {target: [] for target in ROUTE_PROGRESS_TARGETS}
    for place in candidate_places:
        buckets[_nearest_target_progress(float(place.get("route_progress") or 0.0))].append(place)

    for target in buckets:
        buckets[target].sort(key=_place_rank_key)

    selected = []
    seen = set()
    while len(selected) < MAX_STOP_RESULTS:
        added = False
        for target in ROUTE_PROGRESS_TARGETS:
            bucket = buckets[target]
            while bucket:
                place = bucket.pop(0)
                place_id = place.get("place_id")
                if place_id in seen:
                    continue
                seen.add(place_id)
                selected.append(place)
                added = True
                break
            if len(selected) >= MAX_STOP_RESULTS:
                break
        if not added:
            break

    selected.sort(key=lambda item: (float(item.get("route_progress") or 0.0), _place_rank_key(item)))
    return selected[:MAX_STOP_RESULTS]


def _place_rank_key(place):
    return (
        int(place.get("detour_minutes") or 999),
        float(place.get("distance_from_route_m") or 999999),
        -float(place.get("rating") or 0.0),
        -int(place.get("user_ratings_total") or place.get("user_rating_count") or 0),
    )


def _build_stop_doc(route_hash, category, places, search_failed, dev_fallback, sampled_points):
    doc = {
        "route_hash": route_hash,
        "category": category,
        "query": category,
        "source": "google_places_route_corridor_balanced",
        "stop_search_version": BALANCED_STOP_SEARCH_VERSION,
        "places": places,
        "sampled_route_progresses": list(ROUTE_PROGRESS_TARGETS),
        "category_distance_limit_m": _category_distance_limit(category),
        "sampled_points_count": len(sampled_points),
        "dev_fallback": dev_fallback,
        "search_failed": search_failed,
        "created_at": datetime.now(),
        "updated_at": datetime.now(),
        "expires_at": datetime.now() + timedelta(days=7),
    }
    if category == "convenience_store":
        doc["allowed_brands"] = list(CONVENIENCE_STORE_ALLOWED_BRANDS)
    return doc


def _route_cumulative_distances(coords):
    cumulative = [0.0]
    total = 0.0
    for idx in range(1, len(coords)):
        total += calculate_haversine_distance(coords[idx - 1], coords[idx])
        cumulative.append(total)
    return cumulative, total


def _interpolate_point(a, b, ratio):
    ratio = max(0.0, min(1.0, ratio))
    return (a[0] + (b[0] - a[0]) * ratio, a[1] + (b[1] - a[1]) * ratio)


def _point_at_route_progress(coords, cumulative, total_distance, progress):
    if not coords:
        return (0.0, 0.0)
    if len(coords) == 1 or total_distance <= 0:
        return coords[0]
    target_distance = total_distance * progress
    for idx in range(1, len(coords)):
        if cumulative[idx] >= target_distance:
            previous_distance = cumulative[idx - 1]
            segment_distance = cumulative[idx] - previous_distance
            ratio = 0.0 if segment_distance <= 0 else (target_distance - previous_distance) / segment_distance
            return _interpolate_point(coords[idx - 1], coords[idx], ratio)
    return coords[-1]


def _nearest_route_progress(point, coords, cumulative, total_distance):
    if not coords or total_distance <= 0:
        return 0.0, 999999.0
    best_progress = 0.0
    best_distance = 999999.0
    for idx, coord in enumerate(coords):
        distance = calculate_haversine_distance(point, coord)
        if distance < best_distance:
            best_distance = distance
            best_progress = cumulative[idx] / total_distance if idx < len(cumulative) else 0.0
    return best_progress, best_distance


def _unique_points(points):
    seen = set()
    unique = []
    for lat, lng in points:
        key = (round(lat, 5), round(lng, 5))
        if key in seen:
            continue
        seen.add(key)
        unique.append((lat, lng))
    return unique


def _nearest_target_progress(route_progress):
    return min(ROUTE_PROGRESS_TARGETS, key=lambda target: abs(route_progress - target))


def _normalize_airport_place(place_id, name):
    if place_id == AIRPORT_LOCKED_SENTINEL:
        return NGURAH_RAI_AIRPORT_PLACE_ID, name or NGURAH_RAI_AIRPORT_LABEL
    return place_id, name


def _category_distance_limit(category):
    return CATEGORY_DISTANCE_LIMITS_M.get(category or "", DEFAULT_DISTANCE_LIMIT_M)


def _is_allowed_convenience_store(place):
    searchable = " ".join([str(place.get("name") or ""), str(place.get("address") or ""), str(place.get("vicinity") or "")]).lower()
    return any(brand in searchable for brand in CONVENIENCE_STORE_ALLOWED_BRANDS)


def _place_allowed(place, category, keep_place_ids):
    if place.get("place_id") in keep_place_ids:
        return True
    if not (MIN_ROUTE_PROGRESS <= float(place.get("route_progress") or 0.0) <= MAX_ROUTE_PROGRESS):
        return False
    if category == "convenience_store" and not _is_allowed_convenience_store(place):
        return False
    return float(place.get("distance_from_route_m") or 999999) <= _category_distance_limit(category)


def _filter_stop_doc(stops_doc, category=None, keep_place_ids=None):
    keep_place_ids_set = set(keep_place_ids or [])
    doc_category = category or stops_doc.get("category")
    places = stops_doc.get("places") or []
    stops_doc["places"] = [place for place in places if _place_allowed(place, doc_category, keep_place_ids_set)]
    stops_doc["category_distance_limit_m"] = _category_distance_limit(doc_category)
    if doc_category == "convenience_store":
        stops_doc["allowed_brands"] = list(CONVENIENCE_STORE_ALLOWED_BRANDS)


def _filter_stop_response(search_response, keep_place_ids=None):
    keep_place_ids_set = set(keep_place_ids or [])
    optional_stops = search_response.get("optional_stops") or {}
    for category, places in list(optional_stops.items()):
        optional_stops[category] = [place for place in places if _place_allowed(place, category, keep_place_ids_set)]


def install_when_airport_transfer_search_is_ready(attempt: int = 1) -> None:
    module = sys.modules.get("app.services.airport_transfer_search")
    if module is None:
        try:
            module = importlib.import_module("app.services.airport_transfer_search")
        except Exception as exc:
            logger.debug("Airport transfer service import not ready on attempt %s: %s", attempt, exc)
            module = None

    service_class = getattr(module, "AirportTransferSearchService", None) if module else None
    maps_service = getattr(module, "GoogleMapsCacheService", None) if module else None

    if service_class and maps_service:
        patch_airport_transfer_search_service(service_class, maps_service)
        return

    if attempt >= _PATCH_MAX_ATTEMPTS:
        logger.warning("Airport transfer stop catalog patch was not applied after %s attempts", attempt)
        return

    timer = threading.Timer(_PATCH_DELAY_SECONDS, install_when_airport_transfer_search_is_ready, kwargs={"attempt": attempt + 1})
    timer.daemon = True
    timer.start()


install_when_airport_transfer_search_is_ready()
