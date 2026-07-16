from __future__ import annotations

from typing import Any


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


def point_payload(point: dict[str, Any] | None, fallback_label: str = "") -> dict[str, Any]:
    point = point or {}
    location = point.get("location") or {}
    coords = location.get("coordinates") or []
    lng = point.get("lng")
    lat = point.get("lat")
    if (lat in (None, "") or lng in (None, "")) and isinstance(coords, list) and len(coords) >= 2:
        lng = coords[0]
        lat = coords[1]
    return {
        "label": _first_present(point.get("label"), point.get("name"), fallback_label, default=""),
        "name": _first_present(point.get("name"), point.get("label"), fallback_label, default=""),
        "address": point.get("address") or "",
        "place_id": point.get("place_id") or "",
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
    pickup = route.get("pickup") or booking.get("pickup") or {}
    dropoff = route.get("destination") or route.get("dropoff") or booking.get("destination") or booking.get("dropoff") or {}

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
