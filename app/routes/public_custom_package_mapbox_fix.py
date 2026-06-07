from __future__ import annotations

import math
from typing import Any, Optional

import httpx

from app.core.config import settings
from app.routes import admin_packages
from app.routes import public_custom_package_routes as base_routes
from app.routes.public_custom_package_routes import (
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
        if coords:
            return coords
    return None


base_routes._coords_from_value = normalize_lng_lat
base_routes._extract_coordinates = extract_coordinates


def _valid_coords(coords: Optional[list[float]]) -> bool:
    return normalize_lng_lat(coords) is not None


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
        if not current:
            continue
        if cleaned and round(cleaned[-1][0], 6) == round(current[0], 6) and round(cleaned[-1][1], 6) == round(current[1], 6):
            continue
        cleaned.append(current)
    return cleaned


async def _mapbox_route(points: list[list[float]]) -> tuple[float, float, Optional[dict], list[str]]:
    warnings: list[str] = []
    token = _mapbox_token()
    if not token:
        warnings.append("Mapbox access token is not loaded in Docker env. Check MAPBOX_ACCESS_TOKEN.")
        return 0, 0, None, warnings

    route_points = _dedupe_points(points)
    if len(route_points) < 2:
        warnings.append("Not enough unique route points for Mapbox. Using fallback estimate.")
        return 0, 0, None, warnings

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
            return 0, 0, None, warnings
    except Exception as exc:
        warnings.append(f"Mapbox route unavailable. Using fallback estimate. Reason: {exc.__class__.__name__}")
        return 0, 0, None, warnings

    routes = data.get("routes") or []
    if not routes:
        warnings.append("Mapbox returned no route. Using fallback estimate.")
        return 0, 0, None, warnings

    route = routes[0]
    distance_km = float(route.get("distance") or 0) / 1000
    duration_minutes = float(route.get("duration") or 0) / 60
    return distance_km, duration_minutes, route.get("geometry"), warnings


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

    pickup = normalize_lng_lat(payload.pickup_location.coordinates)
    dropoff_raw = payload.pickup_location.coordinates if payload.same_as_pickup else (payload.dropoff_location.coordinates if payload.dropoff_location else None)
    dropoff = normalize_lng_lat(dropoff_raw)

    points: list[list[float]] = []
    if pickup:
        points.append(pickup)
    for destination in payload.destinations:
        coords = normalize_lng_lat(destination.coordinates)
        if coords:
            points.append(coords)
    if dropoff:
        points.append(dropoff)

    distance_km, driving_minutes, geometry, warnings = await _mapbox_route(points)
    if driving_minutes <= 0:
        driving_minutes = max(45, len(payload.destinations) * 38)
        distance_km = max(8.0, len(payload.destinations) * 12.0)

    stop_minutes = sum(destination.estimated_stop_minutes for destination in payload.destinations)
    buffer_minutes = 30 + max(0, len(payload.destinations) - 1) * 10
    total_minutes = math.ceil(driving_minutes + stop_minutes + buffer_minutes)
    daily_limit = _daily_limit(payload.travel_style)
    recommended_days = max(1, math.ceil(total_minutes / daily_limit))
    is_valid = recommended_days <= 3

    if recommended_days > 3:
        warnings.append("This route may require more than 3 days. Please remove some destinations or contact Bro Dewata for a custom quote.")
    elif recommended_days > 1:
        warnings.append(f"This route is better as a {recommended_days}-day itinerary with 10 hours per day.")

    transport_total, currency, transport_total_text = await _estimate_transport_total(payload.vehicle_tier, recommended_days)
    ticket_total, ticket_currency = _estimate_ticket_total(payload.destinations, payload.adults, payload.children)
    pricing_currency = currency or ticket_currency or "IDR"
    grand_total = transport_total + ticket_total
    ticket_required_count = sum(1 for item in payload.destinations if item.ticket_required or item.adult_ticket_price > 0)
    if ticket_required_count:
        warnings.append(f"Entrance ticket estimate includes {ticket_required_count} destination(s). Final ticket prices may be confirmed by Bro Dewata team.")

    return {
        "is_valid": is_valid,
        "destination_count": len(payload.destinations),
        "distance_km": round(distance_km, 1),
        "driving_duration_minutes": int(round(driving_minutes)),
        "stop_duration_minutes": int(stop_minutes),
        "buffer_minutes": int(buffer_minutes),
        "total_estimated_minutes": int(total_minutes),
        "recommended_days": recommended_days,
        "duration_per_day_hours": 10,
        "daily_limit_minutes": daily_limit,
        "warnings": warnings,
        "geometry": geometry,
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
