from __future__ import annotations

from typing import Any

from fastapi import Query

from app.core.database import get_collection
from app.routes import admin_packages
from app.routes.public_custom_package_mapbox_fix import normalize_lng_lat

router = admin_packages.router


def _safe(value: Any):
    if value is None:
        return None
    if isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, list):
        return [_safe(item) for item in value]
    if isinstance(value, dict):
        return {key: _safe(item) for key, item in value.items()}
    return str(value)


def _candidate_values(doc: dict) -> dict:
    alamat = doc.get("alamat") or {}
    return {
        "coordinates": doc.get("coordinates"),
        "koordinat": doc.get("koordinat"),
        "coordinate": doc.get("coordinate"),
        "location": doc.get("location"),
        "geo": doc.get("geo"),
        "alamat.coordinates": alamat.get("coordinates") if isinstance(alamat, dict) else None,
    }


def _debug_coords(doc: dict) -> dict:
    candidates = _candidate_values(doc)
    normalized = None
    source = None
    for key, value in candidates.items():
        coords = normalize_lng_lat(value)
        if coords:
            normalized = coords
            source = key
            break

    google_lat_lng = [normalized[1], normalized[0]] if normalized else None
    in_sanur_area = False
    if normalized:
        lng, lat = normalized
        in_sanur_area = 115.23 <= lng <= 115.29 and -8.73 <= lat <= -8.62

    return {
        "slug": doc.get("slug"),
        "name": doc.get("nama_tempat") or doc.get("name"),
        "area": {
            "kecamatan": (doc.get("alamat") or {}).get("kecamatan") if isinstance(doc.get("alamat"), dict) else None,
            "kabupaten": (doc.get("alamat") or {}).get("kabupaten") if isinstance(doc.get("alamat"), dict) else None,
        },
        "source_field": source,
        "raw_coordinate_candidates": _safe(candidates),
        "mapbox_lng_lat": normalized,
        "google_lat_lng": google_lat_lng,
        "is_in_sanur_area": in_sanur_area,
    }


@router.get("/api/packages/custom/destination-coordinate-debug", tags=["Public Custom Package"])
async def custom_package_destination_coordinate_debug(
    q: str = Query(default="alana", description="Search destination name or slug"),
    limit: int = Query(default=10, ge=1, le=50),
):
    regex = {"$regex": q, "$options": "i"}
    query = {
        "$or": [
            {"nama_tempat": regex},
            {"name": regex},
            {"slug": regex},
            {"alamat.alamat_lengkap": regex},
        ]
    }
    docs = await get_collection("properties").find(query).limit(limit).to_list(length=limit)
    return {
        "query": q,
        "count": len(docs),
        "items": [_debug_coords(doc) for doc in docs],
        "note": "mapbox_lng_lat is the order sent to Mapbox. google_lat_lng is the order commonly shown by Google Maps.",
    }
