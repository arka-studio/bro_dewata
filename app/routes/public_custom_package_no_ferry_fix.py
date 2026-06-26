from __future__ import annotations

from typing import Any, Optional

import httpx

from app.routes import public_custom_package_mapbox_fix as mapbox_fix


async def _mapbox_route_without_ferry(
    points: list[list[float]],
    labels: Optional[list[str]] = None,
) -> tuple[float, float, Optional[dict], list[str], list[dict[str, Any]]]:
    warnings: list[str] = []
    token = mapbox_fix._mapbox_token()
    if not token:
        warnings.append("Mapbox access token is not loaded in Docker env. Check MAPBOX_ACCESS_TOKEN.")
        return 0, 0, None, warnings, []

    route_points, route_labels = mapbox_fix._dedupe_labeled_points(points, labels)
    if len(route_points) < 2:
        warnings.append("Not enough unique route points for Mapbox. Using fallback estimate.")
        return 0, 0, None, warnings, []

    coordinates = ";".join(f"{point[0]},{point[1]}" for point in route_points)
    url = f"{mapbox_fix._mapbox_base_url()}/directions/v5/mapbox/driving/{coordinates}"

    async def request_route(use_unlimited_radius: bool = False):
        params = {
            "access_token": token,
            "geometries": "geojson",
            "overview": "full",
            "steps": "false",
            "alternatives": "false",
            # Critical for Bali-only trips: driving can include ferries by default.
            # Exclude ferry so the route never draws sea crossings.
            "exclude": "ferry",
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
            warnings.append(f"Mapbox no-ferry route unavailable. HTTP {status}. {detail}".strip())
            return 0, 0, None, warnings, []
    except Exception as exc:
        warnings.append(f"Mapbox no-ferry route unavailable. Using fallback estimate. Reason: {exc.__class__.__name__}")
        return 0, 0, None, warnings, []

    routes = data.get("routes") or []
    if not routes:
        warnings.append("Mapbox returned no no-ferry route. Using fallback estimate.")
        return 0, 0, None, warnings, []

    route = routes[0]
    distance_km = float(route.get("distance") or 0) / 1000
    duration_minutes = float(route.get("duration") or 0) / 60
    route_legs = mapbox_fix._build_route_legs(route, route_labels)
    return distance_km, duration_minutes, route.get("geometry"), warnings, route_legs


# The registered FastAPI route function in public_custom_package_mapbox_fix looks up
# _mapbox_route from its module globals at call time, so replacing it here affects
# the existing /api/packages/custom/route-preview handler without duplicating it.
mapbox_fix._mapbox_route = _mapbox_route_without_ferry
