import importlib
import logging
import sys
import threading

logger = logging.getLogger(__name__)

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

    if not getattr(GoogleMapsCacheService, "_category_stop_filter_patch_applied", False):
        original_search_along_route = GoogleMapsCacheService.search_along_route

        async def search_along_route_category_filter(route_hash: str, encoded_polyline: str, category: str):
            stops_doc, cache_status = await original_search_along_route(
                route_hash=route_hash,
                encoded_polyline=encoded_polyline,
                category=category,
            )
            _filter_stop_doc(stops_doc, category=category)
            return stops_doc, cache_status

        GoogleMapsCacheService.search_along_route = staticmethod(search_along_route_category_filter)
        GoogleMapsCacheService._category_stop_filter_patch_applied = True
        logger.info("Airport transfer category stop filter applied: %s", CATEGORY_DISTANCE_LIMITS_M)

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
    logger.info("Airport transfer stop catalog patch applied: stable carousel with category distance limits")


def _normalize_airport_place(place_id: str | None, name: str | None) -> tuple[str | None, str | None]:
    if place_id == AIRPORT_LOCKED_SENTINEL:
        return NGURAH_RAI_AIRPORT_PLACE_ID, name or NGURAH_RAI_AIRPORT_LABEL
    return place_id, name


def _category_distance_limit(category: str | None) -> float:
    return CATEGORY_DISTANCE_LIMITS_M.get(category or "", DEFAULT_DISTANCE_LIMIT_M)


def _is_allowed_convenience_store(place: dict) -> bool:
    searchable = " ".join([
        str(place.get("name") or ""),
        str(place.get("address") or ""),
        str(place.get("vicinity") or ""),
    ]).lower()
    return any(brand in searchable for brand in CONVENIENCE_STORE_ALLOWED_BRANDS)


def _place_allowed(place: dict, category: str | None, keep_place_ids: set[str]) -> bool:
    if place.get("place_id") in keep_place_ids:
        return True

    if category == "convenience_store" and not _is_allowed_convenience_store(place):
        return False

    limit_m = _category_distance_limit(category)
    return float(place.get("distance_from_route_m") or 999999) <= limit_m


def _filter_stop_doc(stops_doc: dict, category: str | None = None, keep_place_ids: list[str] | None = None) -> None:
    keep_place_ids_set = set(keep_place_ids or [])
    doc_category = category or stops_doc.get("category")
    places = stops_doc.get("places") or []
    stops_doc["places"] = [
        place for place in places
        if _place_allowed(place, doc_category, keep_place_ids_set)
    ]
    stops_doc["category_distance_limit_m"] = _category_distance_limit(doc_category)
    if doc_category == "convenience_store":
        stops_doc["allowed_brands"] = list(CONVENIENCE_STORE_ALLOWED_BRANDS)


def _filter_stop_response(search_response: dict, keep_place_ids: list[str] | None = None) -> None:
    keep_place_ids_set = set(keep_place_ids or [])
    optional_stops = search_response.get("optional_stops") or {}
    for category, places in list(optional_stops.items()):
        optional_stops[category] = [
            place for place in places
            if _place_allowed(place, category, keep_place_ids_set)
        ]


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

    timer = threading.Timer(
        _PATCH_DELAY_SECONDS,
        install_when_airport_transfer_search_is_ready,
        kwargs={"attempt": attempt + 1},
    )
    timer.daemon = True
    timer.start()


install_when_airport_transfer_search_is_ready()
