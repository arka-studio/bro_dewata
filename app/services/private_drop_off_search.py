from app.services.airport_transfer_pricing import AirportTransferPricingService
from app.services.google_maps_cache import GoogleMapsCacheService


class PrivateDropOffSearchService:
    @staticmethod
    async def perform_search(
        pickup_place_id: str,
        pickup_name: str,
        destination_place_id: str,
        destination_name: str,
        date: str,
        time: str,
        adults: int,
        luggage: int,
    ) -> dict:
        route_doc, route_cache_status = await GoogleMapsCacheService.get_route(
            pickup_place_id=pickup_place_id,
            pickup_name=pickup_name,
            destination_place_id=destination_place_id,
            destination_name=destination_name,
            intermediate_stops=[],
        )

        distance_meters = route_doc.get("distance_meters", 0)
        active_tiers = await AirportTransferPricingService.get_active_tiers()
        vehicle_options = []

        for tier in active_tiers:
            breakdown = AirportTransferPricingService.calculate_price_breakdown(
                tier=tier,
                distance_meters=distance_meters,
                has_restaurant_stop=False,
            )
            capacity = tier.get("capacity", {}) or {}
            vehicle_options.append(
                {
                    "id": tier.get("id"),
                    "label": tier.get("label"),
                    "description": tier.get("description"),
                    "cover_url": tier.get("cover_url"),
                    "max_pax": capacity.get("max_pax", 4),
                    "max_luggage": capacity.get("max_luggage", 2),
                    "price": breakdown["total"],
                    "currency": breakdown["currency"],
                    "price_breakdown": breakdown,
                }
            )

        vehicle_options.sort(key=lambda item: item["price"])
        recommended_tier = None
        for vehicle in vehicle_options:
            if vehicle["max_pax"] >= adults and vehicle["max_luggage"] >= luggage:
                recommended_tier = vehicle
                break
        if not recommended_tier and vehicle_options:
            recommended_tier = vehicle_options[0]

        return {
            "ok": True,
            "service_type": "private_drop_off",
            "route": {
                "route_hash": route_doc.get("route_hash", ""),
                "distance_meters": distance_meters,
                "distance_text": route_doc.get("distance_text", "0 km"),
                "duration_seconds": route_doc.get("duration_seconds", 0),
                "duration_text": route_doc.get("duration_text", "0m"),
                "encoded_polyline": route_doc.get("encoded_polyline", ""),
                "legs": route_doc.get("legs", []),
                "pickup": route_doc.get("pickup", {}),
                "destination": route_doc.get("destination", {}),
                "transfer_type": "private_drop_off",
            },
            "recommended_tier": recommended_tier,
            "vehicle_options": vehicle_options,
            "optional_stops": {},
            "search_failures": {},
            "price_breakdown": recommended_tier["price_breakdown"] if recommended_tier else {},
            "cache_status": {"route": route_cache_status, "stops": "skipped"},
            "request": {
                "service_type": "private_drop_off",
                "pickup_place_id": pickup_place_id,
                "pickup_name": pickup_name,
                "destination_place_id": destination_place_id,
                "destination_name": destination_name,
                "date": date,
                "time": time,
                "adults": adults,
                "luggage": luggage,
            },
        }
