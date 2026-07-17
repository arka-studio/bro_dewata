from __future__ import annotations

from typing import Any


AIRPORT_LOCKED_SENTINEL = "airport_locked"
NGURAH_RAI_AIRPORT_PLACE_ID = "ChIJM2khUBZE0i0RH8x73W3acd8"
NGURAH_RAI_AIRPORT_LABEL = "I Gusti Ngurah Rai International Airport (DPS Airport, Bali)"
NGURAH_RAI_AIRPORT_ADDRESS = "I Gusti Ngurah Rai International Airport, Tuban, Badung Regency, Bali"
NGURAH_RAI_AIRPORT_LAT = -8.746717
NGURAH_RAI_AIRPORT_LNG = 115.166787


def _as_float(value: Any, default: float = 0.0) -> float:
    try:
        if value in (None, ""):
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def _first_present(*values: Any, default: Any = None) -> Any:
    for value in values:
        if value not in (None, ""):
            return value
    return default


def _is_airport_locked_place(place_id: Any, label: Any = "") -> bool:
    place_text = str(place_id or "").strip()
    label_text = str(label or "").lower()
    return place_text == AIRPORT_LOCKED_SENTINEL or "ngurah rai" in label_text or "dps airport" in label_text


def _normalize_place_id(place_id: Any, label: Any = "") -> str:
    if _is_airport_locked_place(place_id, label):
        return NGURAH_RAI_AIRPORT_PLACE_ID
    return str(place_id or "")


def _request_point(request_details: dict[str, Any], prefix: str) -> dict[str, Any]:
    """Build a point from legacy request_details fields.

    Airport transfer bookings can keep pickup_place_id as the internal sentinel
    `airport_locked`. Driver-facing route payloads must expose a routeable Google
    Place ID plus coordinates instead of the sentinel.
    """
    name = request_details.get(f"{prefix}_name") or request_details.get(f"{prefix}_label") or ""
    point = {
        "place_id": request_details.get(f"{prefix}_place_id") or "",
        "name": name,
        "label": name,
        "address": request_details.get(f"{prefix}_address") or "",
        "lat": request_details.get(f"{prefix}_lat"),
        "lng": request_details.get(f"{prefix}_lng"),
    }
    return {key: value for key, value in point.items() if value not in (None, "")}


def _merge_points(primary: dict[str, Any] | None, fallback: dict[str, Any] | None) -> dict[str, Any]:
    primary = primary or {}
    fallback = fallback or {}
    merged = dict(primary)
    for key, value in fallback.items():
        if merged.get(key) in (None, ""):
            merged[key] = value
    return merged


def point_payload(point: dict[str, Any] | None, fallback_label: str = "") -> dict[str, Any]:
    point = point or {}
    location = point.get("location") or {}
    coords = location.get("coordinates") or []
    label = _first_present(point.get("label"), point.get("name"), fallback_label, default="")
    lng = point.get("lng")
    lat = point.get("lat")
    if (lat in (None, "") or lng in (None, "")) and isinstance(coords, list) and len(coords) >= 2:
        lng = coords[0]
        lat = coords[1]

    place_id = _normalize_place_id(point.get("place_id"), label)
    if _is_airport_locked_place(point.get("place_id"), label):
        label = _first_present(label, NGURAH_RAI_AIRPORT_LABEL, default=NGURAH_RAI_AIRPORT_LABEL)
        lat = _first_present(lat, NGURAH_RAI_AIRPORT_LAT, default=NGURAH_RAI_AIRPORT_LAT)
        lng = _first_present(lng, NGURAH_RAI_AIRPORT_LNG, default=NGURAH_RAI_AIRPORT_LNG)
        address = _first_present(point.get("address"), NGURAH_RAI_AIRPORT_ADDRESS, default=NGURAH_RAI_AIRPORT_ADDRESS)
    else:
        address = point.get("address") or ""

    return {
        "label": label,
        "name": _first_present(point.get("name"), point.get("label"), fallback_label, default=label),
        "address": address,
        "place_id": place_id,
        "lat": _as_float(lat, 0.0),
        "lng": _as_float(lng, 0.0),
    }


def normalize_stop(stop: dict[str, Any], sequence: int) -> dict[str, Any]:
    payload = point_payload(stop, f"Stop {sequence}")
    payload.update(
        {
            "type": "stop",
            "sequence": sequence,
            "category": stop.get("category") or "",
            "computed_stop_fee": stop.get("computed_stop_fee") or stop.get("fee") or 0,
            "detour_km": stop.get("detour_km"),
            "detour_minutes": stop.get("detour_minutes"),
            "detour_duration_text": stop.get("detour_duration_text") or "",
            "route_progress": stop.get("route_progress"),
            "route_progress_percent": stop.get("route_progress_percent"),
            "rating": stop.get("rating"),
        }
    )
    return payload


def stops_from_booking(booking: dict[str, Any]) -> list[dict[str, Any]]:
    raw_stops = booking.get("stops") or booking.get("selected_stops") or []
    if not isinstance(raw_stops, list):
        return []
    stops: list[dict[str, Any]] = []
    for index, stop in enumerate(raw_stops, start=1):
        if isinstance(stop, dict):
            stops.append(normalize_stop(stop, index))
    return stops


def route_points_from_booking(booking: dict[str, Any]) -> list[dict[str, Any]]:
    route = booking.get("route") or {}
    request_details = booking.get("request_details") or {}
    pickup = _merge_points(
        route.get("pickup") or booking.get("pickup") or {},
        _request_point(request_details, "pickup"),
    )
    dropoff = _merge_points(
        route.get("destination") or route.get("dropoff") or booking.get("destination") or booking.get("dropoff") or {},
        _request_point(request_details, "destination"),
    )

    pickup_payload = point_payload(pickup, _first_present(request_details.get("pickup_name"), default="Pickup"))
    pickup_payload.update({"type": "pickup", "sequence": 0})

    stops = stops_from_booking(booking)

    dropoff_payload = point_payload(dropoff, _first_present(request_details.get("destination_name"), default="Drop-off"))
    dropoff_payload.update({"type": "dropoff", "sequence": len(stops) + 1})

    return [pickup_payload, *stops, dropoff_payload]


def route_summary_from_booking(booking: dict[str, Any]) -> str:
    labels = [point.get("label") or point.get("name") for point in route_points_from_booking(booking)]
    labels = [str(label).strip() for label in labels if str(label or "").strip()]
    return " → ".join(labels)


def enrich_transport_stops(booking_payload: dict[str, Any], source_booking: dict[str, Any]) -> dict[str, Any]:
    stops = stops_from_booking(source_booking)
    route_points = route_points_from_booking(source_booking)
    booking_payload["stops"] = stops
    booking_payload["selected_stops"] = stops
    booking_payload["route_points"] = route_points
    booking_payload["route_summary"] = route_summary_from_booking(source_booking)
    booking_payload["has_stops"] = bool(stops)
    booking_payload["stop_count"] = len(stops)
    return booking_payload
