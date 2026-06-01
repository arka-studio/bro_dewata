import asyncio
import logging
from datetime import datetime, timedelta

import httpx

from app.core.config import settings
from app.core.database import get_collection
from app.services.airport_transfer_pricing import AirportTransferPricingService
from app.services.google_maps_cache import (
    GoogleMapsCacheService,
    MOCK_PLACES,
    calculate_haversine_distance,
    decode_polyline,
    get_minimum_distance_to_polyline,
)

logger = logging.getLogger(__name__)

AIRPORT_LOCKED_SENTINEL = "airport_locked"
NGURAH_RAI_AIRPORT_PLACE_ID = "ChIJM2khUBZE0i0RH8x73W3acd8"
NGURAH_RAI_AIRPORT_LABEL = "I Gusti Ngurah Rai International Airport (DPS Airport, Bali)"

STOP_SEARCH_VERSION = 2
ROUTE_PROGRESS_TARGETS = (0.20, 0.35, 0.50, 0.65, 0.80)
MIN_ROUTE_PROGRESS = 0.15
MAX_ROUTE_PROGRESS = 0.90
MAX_DISTANCE_FROM_ROUTE_M = 900.0
NEARBY_RADIUS_M = 1200


def normalize_airport_place_id(place_id: str, name: str) -> tuple[str, str]:
    """Convert the legacy locked airport sentinel into a real Google Place ID.

    The airport transfer form uses `airport_locked` for the read-only airport
    input. Google Routes API cannot route with that internal sentinel, so the
    backend must normalize it before requesting a driving route.
    """
    if place_id == AIRPORT_LOCKED_SENTINEL:
        logger.info(
            "[Airport Transfer Search] Normalized airport_locked to Ngurah Rai Google Place ID."
        )
        return NGURAH_RAI_AIRPORT_PLACE_ID, name or NGURAH_RAI_AIRPORT_LABEL
    return place_id, name


def _route_cumulative_distances(coords: list[tuple[float, float]]) -> tuple[list[float], float]:
    cumulative = [0.0]
    total = 0.0
    for idx in range(1, len(coords)):
        total += calculate_haversine_distance(coords[idx - 1], coords[idx])
        cumulative.append(total)
    return cumulative, total


def _interpolate_point(a: tuple[float, float], b: tuple[float, float], ratio: float) -> tuple[float, float]:
    ratio = max(0.0, min(1.0, ratio))
    return (
        a[0] + (b[0] - a[0]) * ratio,
        a[1] + (b[1] - a[1]) * ratio,
    )


def _point_at_route_progress(
    coords: list[tuple[float, float]],
    cumulative: list[float],
    total_distance: float,
    progress: float,
) -> tuple[float, float]:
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


def _nearest_route_progress(
    point: tuple[float, float],
    coords: list[tuple[float, float]],
    cumulative: list[float],
    total_distance: float,
) -> tuple[float, float]:
    """Return approximate route progress and distance from route for a place."""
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


def _unique_points(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
    seen = set()
    unique = []
    for lat, lng in points:
        key = (round(lat, 5), round(lng, 5))
        if key in seen:
            continue
        seen.add(key)
        unique.append((lat, lng))
    return unique


async def _fetch_nearby_stop_places(
    client: httpx.AsyncClient,
    lat: float,
    lng: float,
    place_type: str,
    key: str,
) -> list[dict]:
    url = "https://maps.googleapis.com/maps/api/place/nearbysearch/json"
    params = {
        "location": f"{lat},{lng}",
        "radius": NEARBY_RADIUS_M,
        "type": place_type,
        "key": key,
    }
    try:
        resp = await client.get(url, params=params, timeout=6.0)
        if resp.status_code == 200:
            return resp.json().get("results", [])
        logger.warning(
            "Nearby Search returned %s for %s near %s,%s",
            resp.status_code,
            place_type,
            lat,
            lng,
        )
    except Exception as exc:
        logger.error("Nearby Search failed for %s near %s,%s: %s", place_type, lat, lng, exc)
    return []


async def search_stops_on_route_corridor(route_hash: str, encoded_polyline: str, category: str) -> tuple[dict, str]:
    """Search stop suggestions on the middle corridor of the route.

    The old logic sampled the first few polyline points, so airport transfers often
    suggested places near the airport. This version samples fixed progress points
    along the route and filters candidates to places that lie on the travel corridor.
    """
    col = get_collection("google_route_stop_cache")
    cached = await col.find_one({
        "route_hash": route_hash,
        "category": category,
        "stop_search_version": STOP_SEARCH_VERSION,
    })
    if cached:
        return cached, "hit"

    decoded_coords = decode_polyline(encoded_polyline)
    if not decoded_coords:
        err_doc = {
            "route_hash": route_hash,
            "category": category,
            "query": category,
            "source": "google_places_route_corridor",
            "stop_search_version": STOP_SEARCH_VERSION,
            "places": [],
            "dev_fallback": False,
            "search_failed": True,
            "created_at": datetime.now(),
            "updated_at": datetime.now(),
            "expires_at": datetime.now() + timedelta(days=7),
        }
        return err_doc, "miss"

    cumulative, route_total_distance = _route_cumulative_distances(decoded_coords)
    sampled_points = _unique_points([
        _point_at_route_progress(decoded_coords, cumulative, route_total_distance, progress)
        for progress in ROUTE_PROGRESS_TARGETS
    ])

    type_map = {
        "restaurant": "restaurant",
        "coffee_shop": "cafe",
        "convenience_store": "convenience_store",
        "pharmacy": "pharmacy",
        "atm": "atm",
        "mini_market": "supermarket",
    }
    place_type = type_map.get(category, "restaurant")

    seen_place_ids = set()
    candidate_places: list[dict] = []

    if settings.GOOGLE_MAPS_API_KEY:
        try:
            async with httpx.AsyncClient() as client:
                tasks = [
                    _fetch_nearby_stop_places(
                        client,
                        point[0],
                        point[1],
                        place_type,
                        settings.GOOGLE_MAPS_API_KEY,
                    )
                    for point in sampled_points
                ]
                results_lists = await asyncio.gather(*tasks)

            for res_list in results_lists:
                for place in res_list:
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
                    point = (lat, lng)
                    route_progress, approx_distance_from_route_m = _nearest_route_progress(
                        point,
                        decoded_coords,
                        cumulative,
                        route_total_distance,
                    )
                    distance_from_route_m = min(
                        approx_distance_from_route_m,
                        get_minimum_distance_to_polyline(point, decoded_coords),
                    )

                    if not (MIN_ROUTE_PROGRESS <= route_progress <= MAX_ROUTE_PROGRESS):
                        continue
                    if distance_from_route_m > MAX_DISTANCE_FROM_ROUTE_M:
                        continue

                    detour_distance_meters = int(distance_from_route_m * 2)
                    detour_minutes = max(0, int(detour_distance_meters / 8.33 / 60))

                    candidate_places.append({
                        "place_id": place_id,
                        "name": place.get("name", "Bali Detour"),
                        "category": category,
                        "lat": lat,
                        "lng": lng,
                        "rating": place.get("rating", 4.5),
                        "user_ratings_total": place.get("user_ratings_total", place.get("user_rating_count", 10)),
                        "address": place.get("vicinity", place.get("formatted_address", "")),
                        "route_progress": round(route_progress, 4),
                        "route_progress_percent": int(route_progress * 100),
                        "detour_minutes": detour_minutes,
                        "detour_km": detour_distance_meters / 1000.0,
                        "distance_from_route_m": distance_from_route_m,
                        "location": {
                            "type": "Point",
                            "coordinates": [lng, lat],
                        },
                        "detour_duration_seconds": detour_minutes * 60,
                        "detour_duration_text": f"+{detour_minutes} min",
                        "detour_distance_meters": detour_distance_meters,
                        "dev_fallback": False,
                    })
        except Exception as exc:
            logger.error("Route-corridor Places search failed: %s", exc)

    is_dev = settings.APP_ENV == "development" or settings.DEBUG
    dev_fallback = False
    search_failed = False

    if not candidate_places:
        if is_dev:
            logger.info("Using dev fallback route-corridor mock stops for category: %s", category)
            dev_fallback = True
            mock_pool = MOCK_PLACES.get(category, MOCK_PLACES["restaurant"])
            fallback_base_points = sampled_points or [decoded_coords[len(decoded_coords) // 2]]

            for idx, item in enumerate(mock_pool):
                base_coords = fallback_base_points[idx % len(fallback_base_points)]
                lat = base_coords[0] + item["lat_offset"]
                lng = base_coords[1] + item["lng_offset"]
                point = (lat, lng)
                route_progress, distance_from_route_m = _nearest_route_progress(
                    point,
                    decoded_coords,
                    cumulative,
                    route_total_distance,
                )
                detour_distance_meters = int(distance_from_route_m * 2)
                detour_minutes = max(0, int(detour_distance_meters / 8.33 / 60))

                candidate_places.append({
                    "place_id": f"mock_{category}_{route_hash[:6]}_{idx}",
                    "name": item["name"],
                    "category": category,
                    "lat": lat,
                    "lng": lng,
                    "rating": item["rating"],
                    "user_ratings_total": item["user_rating_count"],
                    "address": item["formatted_address"],
                    "route_progress": round(route_progress, 4),
                    "route_progress_percent": int(route_progress * 100),
                    "detour_minutes": detour_minutes,
                    "detour_km": detour_distance_meters / 1000.0,
                    "distance_from_route_m": distance_from_route_m,
                    "location": {
                        "type": "Point",
                        "coordinates": [lng, lat],
                    },
                    "detour_duration_seconds": detour_minutes * 60,
                    "detour_duration_text": f"+{detour_minutes} min",
                    "detour_distance_meters": detour_distance_meters,
                    "dev_fallback": True,
                })
        else:
            logger.warning("No route-corridor candidate stops found for category: %s", category)
            search_failed = True

    if candidate_places:
        candidate_places.sort(
            key=lambda item: (
                item.get("route_progress", 0.0),
                item.get("detour_minutes", 999),
                item.get("distance_from_route_m", 999999.0),
                -float(item.get("rating") or 0.0),
            )
        )
        candidate_places = candidate_places[:12]

    stop_doc = {
        "route_hash": route_hash,
        "category": category,
        "query": category,
        "source": "google_places_route_corridor",
        "stop_search_version": STOP_SEARCH_VERSION,
        "places": candidate_places,
        "sampled_route_progresses": list(ROUTE_PROGRESS_TARGETS),
        "dev_fallback": dev_fallback,
        "search_failed": search_failed,
        "created_at": datetime.now(),
        "updated_at": datetime.now(),
        "expires_at": datetime.now() + timedelta(days=7),
    }

    try:
        await col.update_one(
            {"route_hash": route_hash, "category": category, "stop_search_version": STOP_SEARCH_VERSION},
            {"$set": stop_doc},
            upsert=True,
        )
    except Exception as exc:
        logger.error("Failed to save route-corridor stop cache: %s", exc)

    return stop_doc, "miss"


GoogleMapsCacheService.search_along_route = staticmethod(search_stops_on_route_corridor)


class AirportTransferSearchService:
    """
    Orchestration service coordinating place resolution, route calculations, 
    detour searches along routes, and comparative vehicle pricing calculations.
    """

    @staticmethod
    async def perform_search(
        transfer_type: str,
        pickup_place_id: str,
        pickup_name: str,
        destination_place_id: str,
        destination_name: str,
        date: str,
        time: str,
        adults: int,
        luggage: int,
        selected_stop_place_ids: list[str] = None
    ) -> dict:
        """Execute a complete airport transfer search, calculating polylines and pricing tiers, and caching outcomes."""
        stops = selected_stop_place_ids or []

        pickup_place_id, pickup_name = normalize_airport_place_id(pickup_place_id, pickup_name)
        destination_place_id, destination_name = normalize_airport_place_id(destination_place_id, destination_name)
        
        # 1. Fetch / Resolve the route
        route_doc, route_cache_status = await GoogleMapsCacheService.get_route(
            pickup_place_id=pickup_place_id,
            pickup_name=pickup_name,
            destination_place_id=destination_place_id,
            destination_name=destination_name,
            intermediate_stops=stops
        )

        encoded_polyline = route_doc.get("encoded_polyline", "")
        route_hash = route_doc.get("route_hash", "")
        distance_meters = route_doc.get("distance_meters", 0)

        # 2. Check if a restaurant is included in stops
        has_restaurant_stop = False
        for stop_id in stops:
            if "restaurant" in stop_id.lower():
                has_restaurant_stop = True
                break
            # Or resolve place details to check types
            try:
                stop_doc = await GoogleMapsCacheService.resolve_place(stop_id, "Stop Location")
                if "restaurant" in stop_doc.get("types", []) or any("restaurant" in t.lower() for t in stop_doc.get("types", [])):
                    has_restaurant_stop = True
                    break
            except Exception:
                pass

        # 3. Retrieve active vehicle tiers and compute comparative pricing breakdowns
        active_tiers = await AirportTransferPricingService.get_active_tiers()
        vehicle_options = []

        for tier in active_tiers:
            breakdown = AirportTransferPricingService.calculate_price_breakdown(
                tier=tier,
                distance_meters=distance_meters,
                has_restaurant_stop=has_restaurant_stop
            )
            
            pax_capacity = tier.get("capacity", {}).get("max_pax", 4)
            lug_capacity = tier.get("capacity", {}).get("max_luggage", 2)
            
            vehicle_options.append({
                "id": tier.get("id"),
                "label": tier.get("label"),
                "description": tier.get("description"),
                "cover_url": tier.get("cover_url"),
                "max_pax": pax_capacity,
                "max_luggage": lug_capacity,
                "price": breakdown["total"],
                "currency": breakdown["currency"],
                "price_breakdown": breakdown
            })

        # Sort vehicle options by price or standard sorting order
        vehicle_options.sort(key=lambda v: v["price"])

        # Determine recommended tier: first active tier in sorted list matching capacities
        recommended_tier = None
        for v in vehicle_options:
            # Recommending a vehicle that fits passengers and luggage
            if v["max_pax"] >= adults and v["max_luggage"] >= luggage:
                recommended_tier = v
                break
        
        # Fallback to cheapest if none match
        if not recommended_tier and vehicle_options:
            recommended_tier = vehicle_options[0]

        # 4. Search along route detour options for each optional stop category
        stop_categories = [
            "restaurant", "coffee_shop", "convenience_store", 
            "pharmacy", "atm", "mini_market"
        ]
        optional_stops = {}
        search_failures = {}
        stops_cache_status = "hit"

        for cat in stop_categories:
            stops_doc, cat_cache = await GoogleMapsCacheService.search_along_route(
                route_hash=route_hash,
                encoded_polyline=encoded_polyline,
                category=cat
            )
            optional_stops[cat] = stops_doc.get("places", [])
            search_failures[cat] = stops_doc.get("search_failed", False)
            if cat_cache == "miss":
                stops_cache_status = "miss"

        # Pricing breakdown representing the recommended vehicle
        recommended_breakdown = recommended_tier["price_breakdown"] if recommended_tier else {}

        return {
            "ok": True,
            "route": {
                "route_hash": route_hash,
                "distance_meters": distance_meters,
                "distance_text": route_doc.get("distance_text", "0 km"),
                "duration_seconds": route_doc.get("duration_seconds", 0),
                "duration_text": route_doc.get("duration_text", "0m"),
                "encoded_polyline": encoded_polyline,
                "legs": route_doc.get("legs", []),
                "pickup": route_doc["pickup"],
                "destination": route_doc["destination"],
                "transfer_type": transfer_type
            },
            "recommended_tier": recommended_tier,
            "vehicle_options": vehicle_options,
            "optional_stops": optional_stops,
            "search_failures": search_failures,
            "price_breakdown": recommended_breakdown,
            "cache_status": {
                "route": route_cache_status,
                "stops": stops_cache_status
            }
        }
