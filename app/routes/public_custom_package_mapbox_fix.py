from __future__ import annotations

import math
from typing import Any, Optional

import httpx

from app.core.config import settings
from app.routes import admin_packages
from app.routes import public_custom_package_routes as base_routes
from app.routes.public_custom_package_routes import (
    CustomDestinationPayload,
    CustomRoutePreviewPayload,
    _daily_limit,
    _estimate_ticket_total,
    _estimate_transport_total,
    _money,
)

router = admin_packages.router


def _to_float(value: Any) -> Optional[float]:
    try:
        if value in (None, ""):
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _looks_like_bali_lng_lat(first: float, second: float) -> bool:
    return 114.0 <= first <= 116.5 and -9.8 <= second <= -7.2


def _looks_like_bali_lat_lng(first: float, second: float) -> bool:
    return -9.8 <= first <= -7.2 and 114.0 <= second <= 116.5


def normalize_lng_lat(value: Any) -> Optional[list[float]]:
    """Return Mapbox order [lng, lat] from GeoJSON [lng, lat] or Google [lat, lng]."""
    if isinstance(value, dict):
        nested = normalize_lng_lat(value.get("coordinates"))
        if nested:
            return nested
        lat = _to_float(value.get("lat") or value.get("latitude"))
        lng = _to_float(value.get("lng") or value.get("longitude"))
        if lat is not None and lng is not None:
            return [lng, lat]
        return None

    if isinstance(value, (list, tuple)) and len(value) >= 2:
        first = _to_float(value[0])
        second = _to_float(value[1])
        if first is None or second is None:
            return None

        if _looks_like_bali_lng_lat(first, second):
            return [first, second]
        if _looks_like_bali_lat_lng(first, second):
            return [second, first]

        if -180 <= first <= 180 and -90 <= second <= 90:
            return [first, second]
        if -90 <= first <= 90 and -180 <= second <= 180:
            return [second, first]
    return None


def _is_supported_bali_coordinate(coords: list[float]) -> bool:
    """Guard against bad Java/sea coordinates in properties while keeping Bali and nearby Nusa islands."""
    lng, lat = coords[0], coords[1]
    if not (114.20 <= lng <= 116.05 and -9.10 <= lat <= -7.75):
        return False
    # West-south of Bali's strait is usually Java/Alas Purwo/Meru Betiri, not Bali Barat.
    # Valid Bali Barat/Gilimanuk coordinates are further north, around lat -8.1 to -8.3.
    if lng < 114.78 and lat < -8.40:
        return False
    return True


def extract_coordinates(doc: dict) -> Optional[list[float]]:
    candidates = [
        doc.get("coordinates"),
        doc.get("koordinat"),
        doc.get("coordinate"),
        doc.get("location"),
        doc.get("geo"),
        (doc.get("alamat") or {}).get("coordinates") if isinstance(doc.get("alamat"), dict) else None,
    ]
    for candidate in candidates:
        coords = normalize_lng_lat(candidate)
        if coords and _is_supported_bali_coordinate(coords):
            return coords
    return None


base_routes._coords_from_value = normalize_lng_lat
base_routes._extract_coordinates = extract_coordinates


def _valid_coords(coords: Optional[list[float]]) -> bool:
    normalized = normalize_lng_lat(coords)
    return bool(normalized and _is_supported_bali_coordinate(normalized))


def _remove_existing(path: str, method: str) -> None:
    router.routes[:] = [
        route
        for route in router.routes
        if not (getattr(route, "path", None) == path and method in (getattr(route, "methods", set()) or set()))
    ]


_remove_existing("/api/packages/custom/route-preview", "POST")
_remove_existing("/api/packages/custom/mapbox-status", "GET")


def _mapbox_token() -> str:
    token = (settings.MAPBOX_ACCESS_TOKEN or "").strip().strip('"').strip("'")
    if token.startswith("http://") or token.startswith("https://"):
        return ""
    return token


def _mapbox_base_url() -> str:
    base_url = (settings.MAPBOX_API or "").strip().strip('"').strip("'").rstrip("/")
    if base_url.startswith(("http://", "https://")):
        return base_url
    return "https://api.mapbox.com"


def _dedupe_points(points: list[list[float]]) -> list[list[float]]:
    cleaned: list[list[float]] = []
    for point in points:
        current = normalize_lng_lat(point)
        if not current or not _is_supported_bali_coordinate(current):
            continue
        if cleaned and round(cleaned[-1][0], 6) == round(current[0], 6) and round(cleaned[-1][1], 6) == round(current[1], 6):
            continue
        cleaned.append(current)
    return cleaned


def _dedupe_labeled_points(points: list[list[float]], labels: Optional[list[str]] = None) -> tuple[list[list[float]], list[str]]:
    cleaned_points: list[list[float]] = []
    cleaned_labels: list[str] = []
    labels = labels or []
    for index, point in enumerate(points):
        current = normalize_lng_lat(point)
        if not current or not _is_supported_bali_coordinate(current):
            continue
        label = str(labels[index] if index < len(labels) and labels[index] else f"Point {index + 1}").strip()
        if (
            cleaned_points
            and round(cleaned_points[-1][0], 6) == round(current[0], 6)
            and round(cleaned_points[-1][1], 6) == round(current[1], 6)
        ):
            continue
        cleaned_points.append(current)
        cleaned_labels.append(label)
    return cleaned_points, cleaned_labels


def _build_route_legs(route: dict, labels: list[str]) -> list[dict[str, Any]]:
    legs = route.get("legs") or []
    items: list[dict[str, Any]] = []
    for index, leg in enumerate(legs):
        from_name = labels[index] if index < len(labels) else f"Point {index + 1}"
        to_name = labels[index + 1] if index + 1 < len(labels) else f"Point {index + 2}"
        duration_seconds = float(leg.get("duration") or 0)
        distance_meters = float(leg.get("distance") or 0)
        items.append({
            "from": from_name,
            "to": to_name,
            "duration_seconds": int(round(duration_seconds)),
            "duration_minutes": int(round(duration_seconds / 60)),
            "distance_meters": int(round(distance_meters)),
            "distance_km": round(distance_meters / 1000, 1),
        })
    return items


def _haversine_km(a: list[float], b: list[float]) -> float:
    lng1, lat1, lng2, lat2 = map(math.radians, [a[0], a[1], b[0], b[1]])
    d_lng = lng2 - lng1
    d_lat = lat2 - lat1
    h = math.sin(d_lat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(d_lng / 2) ** 2
    return 6371.0 * 2 * math.asin(math.sqrt(h))


def _nearest_neighbor_order(start: list[float], destinations: list[tuple[CustomDestinationPayload, list[float]]]) -> list[tuple[CustomDestinationPayload, list[float]]]:
    remaining = destinations[:]
    ordered: list[tuple[CustomDestinationPayload, list[float]]] = []
    current = start
    while remaining:
        idx, item = min(enumerate(remaining), key=lambda pair: _haversine_km(current, pair[1][1]))
        ordered.append(item)
        current = item[1]
        remaining.pop(idx)
    return ordered


async def _mapbox_route(points: list[list[float]], labels: Optional[list[str]] = None) -> tuple[float, float, Optional[dict], list[str], list[dict[str, Any]]]:
    warnings: list[str] = []
    token = _mapbox_token()
    if not token:
        warnings.append("Mapbox access token is not loaded in Docker env. Check MAPBOX_ACCESS_TOKEN.")
        return 0, 0, None, warnings, []

    route_points, route_labels = _dedupe_labeled_points(points, labels)
    if len(route_points) < 2:
        warnings.append("Not enough unique route points for Mapbox. Using fallback estimate.")
        return 0, 0, None, warnings, []

    coordinates = ";".join(f"{point[0]},{point[1]}" for point in route_points)
    url = f"{_mapbox_base_url()}/directions/v5/mapbox/driving/{coordinates}"

    async def request_route(use_unlimited_radius: bool = False):
        params = {
            "access_token": token,
            "geometries": "geojson",
            "overview": "full",
            "steps": "false",
            "alternatives": "false",
        }
        if use_unlimited_radius:
            params["radiuses"] = ";".join("unlimited" for _ in route_points)
        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.get(url, params=params)
            response.raise_for_status()
            return response.json()

    try:
        data = await request_route(False)
    except httpx.HTTPStatusError:
        try:
            data = await request_route(True)
            warnings.append("Mapbox route used wider snapping radius for one or more destinations.")
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code if exc.response is not None else "unknown"
            detail = ""
            if exc.response is not None:
                try:
                    payload = exc.response.json()
                    detail = payload.get("message") or payload.get("code") or ""
                except Exception:
                    detail = (exc.response.text or "")[:120]
            warnings.append(f"Mapbox route unavailable. HTTP {status}. {detail}".strip())
            return 0, 0, None, warnings, []
    except Exception as exc:
        warnings.append(f"Mapbox route unavailable. Using fallback estimate. Reason: {exc.__class__.__name__}")
        return 0, 0, None, warnings, []

    routes = data.get("routes") or []
    if not routes:
        warnings.append("Mapbox returned no route. Using fallback estimate.")
        return 0, 0, None, warnings, []

    route = routes[0]
    distance_km = float(route.get("distance") or 0) / 1000
    duration_minutes = float(route.get("duration") or 0) / 60
    route_legs = _build_route_legs(route, route_labels)
    return distance_km, duration_minutes, route.get("geometry"), warnings, route_legs


@router.get("/api/packages/custom/mapbox-status", tags=["Public Custom Package"])
async def custom_package_mapbox_status_fix():
    token = _mapbox_token()
    return {
        "mapbox_token_loaded": bool(token),
        "mapbox_token_prefix": token[:3] if token else "",
        "mapbox_base_url": _mapbox_base_url(),
        "mapbox_api_env_loaded": bool((settings.MAPBOX_API or "").strip()),
    }


@router.post("/api/packages/custom/route-preview", tags=["Public Custom Package"])
async def custom_package_route_preview_fix(payload: CustomRoutePreviewPayload):
    if not payload.destinations:
        return {
            "is_valid": False,
            "destination_count": 0,
            "distance_km": 0,
            "driving_duration_minutes": 0,
            "stop_duration_minutes": 0,
            "buffer_minutes": 0,
            "total_estimated_minutes": 0,
            "recommended_days": 1,
            "duration_per_day_hours": 10,
            "daily_limit_minutes": _daily_limit(payload.travel_style),
            "route_legs": [],
            "warnings": ["Please add at least one destination."],
            "pricing": {
                "transport_total": 0,
                "ticket_total": 0,
                "grand_total": 0,
                "currency": "IDR",
                "transport_total_text": "On request",
                "ticket_total_text": "On request",
                "grand_total_text": "On request",
            },
            "geometry": None,
        }

    warnings: list[str] = []
    pickup = normalize_lng_lat(payload.pickup_location.coordinates)
    dropoff_raw = payload.pickup_location.coordinates if payload.same_as_pickup else (payload.dropoff_location.coordinates if payload.dropoff_location else None)
    dropoff = normalize_lng_lat(dropoff_raw)
    if pickup and not _is_supported_bali_coordinate(pickup):
        warnings.append("Pickup coordinate is outside supported Bali route area. Using fallback estimate.")
        pickup = None
    if dropoff and not _is_supported_bali_coordinate(dropoff):
        warnings.append("Drop-off coordinate is outside supported Bali route area. Using fallback estimate.")
        dropoff = None

    valid_destinations: list[tuple[CustomDestinationPayload, list[float]]] = []
    invalid_names: list[str] = []
    for destination in payload.destinations:
        coords = normalize_lng_lat(destination.coordinates)
        if coords and _is_supported_bali_coordinate(coords):
            valid_destinations.append((destination, coords))
        else:
            invalid_names.append(destination.name or destination.slug)
    if invalid_names:
        warnings.append("Some destination coordinates look outside Bali/invalid and were excluded from the route map: " + ", ".join(invalid_names[:4]))

    points: list[list[float]] = []
    point_labels: list[str] = []
    ordered_destinations = valid_destinations
    if pickup:
        ordered_destinations = _nearest_neighbor_order(pickup, valid_destinations)
        points.append(pickup)
        point_labels.append(payload.pickup_location.name or "Pickup")
    else:
        ordered_destinations = valid_destinations

    for destination, coords in ordered_destinations:
        points.append(coords)
        point_labels.append(destination.name or destination.slug or "Destination")
    if dropoff:
        points.append(dropoff)
        if payload.same_as_pickup:
            point_labels.append("Back to pickup")
        else:
            point_labels.append((payload.dropoff_location.name if payload.dropoff_location else "") or "Drop-off")

    distance_km, driving_minutes, route_geometry, mapbox_warnings, route_legs = await _mapbox_route(points, point_labels)
    warnings.extend(mapbox_warnings)
    if driving_minutes <= 0:
        driving_minutes = max(45, len(valid_destinations) * 38)
        distance_km = max(8.0, len(valid_destinations) * 12.0)
        route_legs = []

    destination_payloads = [destination for destination, _ in ordered_destinations]
    stop_minutes = sum(destination.estimated_stop_minutes for destination in destination_payloads)
    buffer_minutes = 30 + max(0, len(destination_payloads) - 1) * 10
    total_minutes = math.ceil(driving_minutes + stop_minutes + buffer_minutes)
    daily_limit = _daily_limit(payload.travel_style)
    recommended_days = max(1, math.ceil(total_minutes / daily_limit))
    is_valid = recommended_days <= 3 and not invalid_names

    if recommended_days > 3:
        warnings.append("This route may require more than 3 days. Please remove some destinations or contact Bro Dewata for a custom quote.")
    elif recommended_days > 1:
        warnings.append(f"This route is better as a {recommended_days}-day itinerary with 10 hours per day.")
    if len(destination_payloads) >= 2:
        warnings.append("Route order is automatically optimized from the pickup point to reduce backtracking.")
    if route_legs:
        warnings.append("Driving leg details are estimated by Mapbox and may change with traffic and road conditions.")

    transport_total, currency, transport_total_text = await _estimate_transport_total(payload.vehicle_tier, recommended_days)
    ticket_total, ticket_currency = _estimate_ticket_total(destination_payloads, payload.adults, payload.children)
    pricing_currency = currency or ticket_currency or "IDR"
    grand_total = transport_total + ticket_total
    ticket_required_count = sum(1 for item in destination_payloads if item.ticket_required or item.adult_ticket_price > 0)
    if ticket_required_count:
        warnings.append(f"Entrance ticket estimate includes {ticket_required_count} destination(s). Final ticket prices may be confirmed by Bro Dewata team.")

    return {
        "is_valid": is_valid,
        "destination_count": len(destination_payloads),
        "excluded_destination_count": len(invalid_names),
        "ordered_slugs": [destination.slug for destination in destination_payloads],
        "distance_km": round(distance_km, 1),
        "driving_duration_minutes": int(round(driving_minutes)),
        "stop_duration_minutes": int(stop_minutes),
        "buffer_minutes": int(buffer_minutes),
        "total_estimated_minutes": int(total_minutes),
        "recommended_days": recommended_days,
        "duration_per_day_hours": 10,
        "daily_limit_minutes": daily_limit,
        "route_legs": route_legs,
        "warnings": warnings,
        "geometry": route_geometry,
        "pricing": {
            "transport_total": transport_total,
            "ticket_total": ticket_total,
            "grand_total": grand_total,
            "currency": pricing_currency,
            "transport_total_text": transport_total_text,
            "ticket_total_text": _money(ticket_total, ticket_currency),
            "grand_total_text": _money(grand_total, pricing_currency),
            "note": "Estimated total includes private transport and available entrance ticket data. Final price may be confirmed by Bro Dewata team.",
        },
    }
