"""Custom Mapbox Matrix ordering for admin package builder routes."""

from __future__ import annotations

from typing import Any

from fastapi import Depends, HTTPException, Request
import httpx

from app.core.auth import require_admin
from app.core.database import get_collection
from app.routes import admin_packages as package_routes

router = package_routes.router
logger = package_routes.logger


def _coordinate_pair(coordinate: Any, label: str) -> list[float]:
    """Validate and normalize a coordinate pair in [lng, lat] format."""
    if len(coordinate or []) != 2:
        raise HTTPException(status_code=400, detail=f"{label} coordinates must be in [lng, lat] format.")

    try:
        lng = float(coordinate[0])
        lat = float(coordinate[1])
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail=f"{label} coordinates must contain valid numbers.")

    return [lng, lat]


def _get_pickup_coordinates(payload: dict, package: dict) -> list[float]:
    pickup_coordinates = (
        payload.get("pickup_coordinates")
        or (payload.get("pickup") or {}).get("coordinates")
        or package.get("pickup_coordinates")
        or (package.get("pickup") or {}).get("coordinates")
    )
    return _coordinate_pair(pickup_coordinates, "Pickup")


async def _call_mapbox_matrix(coordinates: list[list[float]]) -> dict:
    """Return Mapbox road-duration and road-distance matrix for all coordinates."""
    token = package_routes._mapbox_token()
    if not token:
        raise HTTPException(status_code=400, detail="Mapbox token is not configured.")

    if len(coordinates) < 2:
        raise HTTPException(status_code=400, detail="At least two coordinates are required.")

    if len(coordinates) > 25:
        raise HTTPException(status_code=400, detail="Too many coordinates for Mapbox Matrix. Maximum supported is 25.")

    coord_parts = [f"{coordinate[0]},{coordinate[1]}" for coordinate in coordinates]
    url = "https://api.mapbox.com/directions-matrix/v1/mapbox/driving/" + ";".join(coord_parts)
    params = {"access_token": token, "annotations": "duration,distance"}

    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.get(url, params=params)

    if response.status_code >= 400:
        raise HTTPException(status_code=400, detail=f"Mapbox Matrix request failed: {response.text[:240]}")

    data = response.json()
    if data.get("code") != "Ok":
        raise HTTPException(status_code=400, detail=f"Mapbox Matrix failed: {data.get('message') or data.get('code')}")

    if not data.get("durations") or not data.get("distances"):
        raise HTTPException(status_code=400, detail="Mapbox Matrix returned empty durations or distances.")

    return data


async def _order_destinations_nearest_neighbor_by_road_duration(
    pickup_coordinates: list[float],
    destinations: list[dict],
) -> dict:
    """
    Order destinations by greedy nearest-neighbor using Mapbox road duration.

    The first stop is the fastest reachable destination from pickup. Each next stop
    is selected from the current destination, not from the original pickup point.
    """
    coordinates = [pickup_coordinates]
    for destination in destinations:
        coordinates.append(_coordinate_pair(destination.get("coordinates"), destination.get("slug") or "Destination"))

    matrix = await _call_mapbox_matrix(coordinates)
    durations = matrix["durations"]
    distances = matrix["distances"]

    remaining_indexes = set(range(1, len(destinations) + 1))
    current_index = 0
    current_name = "Pickup"
    ordered_destinations: list[dict] = []
    route_legs: list[dict] = []

    while remaining_indexes:
        candidates = []
        for destination_index in remaining_indexes:
            duration_seconds = durations[current_index][destination_index]
            distance_meters = distances[current_index][destination_index]
            if duration_seconds is None or distance_meters is None:
                continue
            candidates.append({
                "matrix_index": destination_index,
                "duration_seconds": float(duration_seconds),
                "distance_meters": float(distance_meters),
            })

        if not candidates:
            raise HTTPException(status_code=400, detail="No reachable next destination found from current route position.")

        candidates.sort(key=lambda item: item["duration_seconds"])
        selected = candidates[0]
        selected_index = selected["matrix_index"]
        selected_destination = dict(destinations[selected_index - 1])

        route_legs.append({
            "from": current_name,
            "to": selected_destination.get("name") or selected_destination.get("slug"),
            "duration_seconds": round(selected["duration_seconds"]),
            "duration_minutes": round(selected["duration_seconds"] / 60),
            "distance_meters": round(selected["distance_meters"]),
            "distance_km": round(selected["distance_meters"] / 1000, 2),
        })

        ordered_destinations.append(selected_destination)
        remaining_indexes.remove(selected_index)
        current_index = selected_index
        current_name = selected_destination.get("name") or selected_destination.get("slug")

    for index, destination in enumerate(ordered_destinations, start=1):
        destination["sort_order"] = index

    return {
        "strategy": "nearest_neighbor_mapbox_matrix_duration",
        "provider": "mapbox",
        "profile": "driving",
        "pickup_coordinates": pickup_coordinates,
        "ordered_destinations": ordered_destinations,
        "ordered_slugs": [destination.get("slug") for destination in ordered_destinations],
        "route_legs": route_legs,
    }


async def _call_mapbox_fixed_route(
    pickup_coordinates: list[float],
    destinations: list[dict],
    included_hours: int,
) -> dict:
    """Validate the custom ordered route with Mapbox Directions without reordering stops."""
    token = package_routes._mapbox_token()
    if not token:
        raise HTTPException(status_code=400, detail="Mapbox token is not configured.")

    coordinates = [pickup_coordinates] + [
        _coordinate_pair(destination.get("coordinates"), destination.get("slug") or "Destination")
        for destination in destinations
    ]

    coord_parts = [f"{coordinate[0]},{coordinate[1]}" for coordinate in coordinates]
    url = "https://api.mapbox.com/directions/v5/mapbox/driving/" + ";".join(coord_parts)
    params = {
        "access_token": token,
        "geometries": "geojson",
        "overview": "full",
        "steps": "false",
    }

    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.get(url, params=params)

    if response.status_code >= 400:
        raise HTTPException(status_code=400, detail=f"Mapbox route check failed: {response.text[:240]}")

    data = response.json()
    routes = data.get("routes") or []
    if not routes:
        raise HTTPException(status_code=400, detail="Mapbox did not return a route.")

    route = routes[0]
    duration_minutes = (route.get("duration") or 0) / 60
    status, warnings = package_routes._route_status(duration_minutes, included_hours)
    ordered_slugs = [destination.get("slug") for destination in destinations]

    return {
        "provider": "mapbox",
        "profile": "driving",
        "status": status,
        "route_score": 100 if status == "good" else 60 if status == "warning" else 0,
        "estimated_duration_minutes": round(duration_minutes),
        "estimated_distance_km": round((route.get("distance") or 0) / 1000, 1),
        "leg_duration_minutes": [round((leg.get("duration") or 0) / 60) for leg in (route.get("legs") or [])],
        "optimized_order": ordered_slugs,
        "warning_messages": warnings,
        "geometry": route.get("geometry"),
        "checked_at": package_routes._now(),
    }


@router.post("/api/admin/packages/{slug}/check-route-ordered")
async def check_package_route_ordered_api(request: Request, slug: str, admin: dict = Depends(require_admin)):
    """Check package route using pickup-aware custom Mapbox Matrix ordering."""
    logger.info("[Package Route Ordered] check-route requested: slug=%s", slug)
    package = await get_collection("packages").find_one({"slug": slug})
    if not package:
        raise HTTPException(status_code=404, detail="Package not found.")

    payload = await request.json()
    destinations = await package_routes._normalize_destinations({
        "destinations": payload.get("destinations") or package.get("destinations") or []
    })
    if len(destinations) < 2:
        raise HTTPException(status_code=400, detail="At least two destinations are required.")

    unit = package.get("unit") or {}
    duration_key = payload.get("duration_key") or unit.get("duration_key") or "price_10h"
    included_hours = package_routes.DURATION_OPTIONS.get(duration_key) or unit.get("included_duration_hours")
    if not included_hours:
        raise HTTPException(status_code=400, detail="Select a unit duration before checking route.")

    pickup_coordinates = _get_pickup_coordinates(payload, package)
    route_ordering = await _order_destinations_nearest_neighbor_by_road_duration(
        pickup_coordinates=pickup_coordinates,
        destinations=destinations,
    )
    ordered_destinations = route_ordering["ordered_destinations"]

    route = await _call_mapbox_fixed_route(pickup_coordinates, ordered_destinations, int(included_hours))
    route["custom_ordering"] = {
        "strategy": route_ordering["strategy"],
        "provider": route_ordering["provider"],
        "profile": route_ordering["profile"],
        "pickup_coordinates": route_ordering["pickup_coordinates"],
        "ordered_slugs": route_ordering["ordered_slugs"],
        "route_legs": route_ordering["route_legs"],
    }

    package_for_validation = {
        **package,
        "package_area": package.get("package_area") or package.get("route_area") or package_routes._infer_package_area(package),
    }
    route = await package_routes._apply_business_validation(
        package_for_validation,
        route,
        ordered_destinations,
        int(included_hours),
    )

    update = {
        "pickup_coordinates": pickup_coordinates,
        "destinations": ordered_destinations,
        "route": route,
        "package_area": route.get("business_validation", {}).get("package_area") or package.get("package_area") or "custom",
        "route_area": route.get("business_validation", {}).get("package_area") or package.get("route_area") or "custom",
        "is_route_valid": route["status"] == "good",
        "updated_at": package_routes._now(),
    }
    await get_collection("packages").update_one({"slug": slug}, {"$set": update})

    logger.info(
        "[Package Route Ordered] saved route result: slug=%s status=%s ordered_slugs=%s",
        slug,
        route.get("status"),
        route.get("custom_ordering", {}).get("ordered_slugs"),
    )
    return package_routes._serialize(route)
