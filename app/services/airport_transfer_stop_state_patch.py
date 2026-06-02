import logging

logger = logging.getLogger(__name__)

MAX_DISTANCE_FROM_ROUTE_M = 50.0
STOP_SEARCH_VERSION = 4


def patch_airport_transfer_search_service(AirportTransferSearchService, GoogleMapsCacheService):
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
            _filter_stop_distance(selected_response)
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

        _filter_stop_distance(base_response)
        selected_response["optional_stops"] = base_response.get("optional_stops", {})
        selected_response["search_failures"] = base_response.get("search_failures", {})
        selected_response.setdefault("cache_status", {})["stops"] = base_response.get("cache_status", {}).get("stops", "miss")
        selected_response["stop_catalog_source"] = "base_route_without_selected_stops"

        return selected_response

    AirportTransferSearchService.perform_search = staticmethod(perform_search_with_stable_stop_catalog)
    logger.info("Airport transfer stop catalog patch applied: stable carousel, max distance %sm", MAX_DISTANCE_FROM_ROUTE_M)


def _filter_stop_distance(search_response: dict) -> None:
    optional_stops = search_response.get("optional_stops") or {}
    for category, places in list(optional_stops.items()):
        optional_stops[category] = [
            place for place in places
            if float(place.get("distance_from_route_m") or 999999) <= MAX_DISTANCE_FROM_ROUTE_M
        ]
