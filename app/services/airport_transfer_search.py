import logging
from app.services.google_maps_cache import GoogleMapsCacheService
from app.services.airport_transfer_pricing import AirportTransferPricingService

logger = logging.getLogger(__name__)

AIRPORT_LOCKED_SENTINEL = "airport_locked"
NGURAH_RAI_AIRPORT_PLACE_ID = "ChIJM2khUBZE0i0RH8x73W3acd8"
NGURAH_RAI_AIRPORT_LABEL = "I Gusti Ngurah Rai International Airport (DPS Airport, Bali)"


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
