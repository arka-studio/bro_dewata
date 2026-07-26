from __future__ import annotations

import logging
from typing import Any
from urllib.parse import quote

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)

PROPERTY_TYPES = {
    "tourist_attraction",
    "restaurant",
    "cafe",
    "hotel",
    "villa",
    "beach",
    "temple",
    "waterfall",
    "activity",
    "point_of_interest",
}

GOOGLE_TYPE_TO_PROPERTY_TYPE = {
    "restaurant": "restaurant",
    "cafe": "cafe",
    "coffee_shop": "cafe",
    "hotel": "hotel",
    "lodging": "hotel",
    "resort_hotel": "hotel",
    "motel": "hotel",
    "hostel": "hotel",
    "guest_house": "hotel",
    "bed_and_breakfast": "hotel",
    "extended_stay_hotel": "hotel",
    "cottage": "villa",
    "villa": "villa",
    "beach": "beach",
    "hindu_temple": "temple",
    "place_of_worship": "temple",
    "waterfall": "waterfall",
    "tourist_attraction": "tourist_attraction",
    "historical_place": "tourist_attraction",
    "cultural_landmark": "tourist_attraction",
    "museum": "tourist_attraction",
    "art_gallery": "tourist_attraction",
    "monument": "tourist_attraction",
    "castle": "tourist_attraction",
    "botanical_garden": "tourist_attraction",
    "amusement_park": "tourist_attraction",
    "aquarium": "tourist_attraction",
    "zoo": "tourist_attraction",
    "adventure_sports_center": "activity",
    "tour_agency": "activity",
    "hiking_area": "activity",
    "cycling_park": "activity",
    "sports_activity_location": "activity",
    "point_of_interest": "point_of_interest",
    "park": "point_of_interest",
    "city_park": "point_of_interest",
    "natural_feature": "point_of_interest",
    "landmark": "point_of_interest",
}

PLACE_DETAILS_FIELD_MASK = ",".join(
    [
        "id",
        "displayName",
        "formattedAddress",
        "addressComponents",
        "location",
        "types",
        "primaryType",
        "primaryTypeDisplayName",
        "googleMapsTypeLabel",
        "businessStatus",
        "googleMapsUri",
        "internationalPhoneNumber",
        "nationalPhoneNumber",
        "websiteUri",
        "rating",
        "userRatingCount",
        "movedPlaceId",
    ]
)


class GooglePlacesImportError(RuntimeError):
    def __init__(self, message: str, *, status_code: int = 502):
        super().__init__(message)
        self.status_code = status_code


def _clean(value: Any) -> str:
    return str(value or "").strip()


def _component_map(components: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    mapped: dict[str, dict[str, Any]] = {}
    for component in components:
        for component_type in component.get("types") or []:
            mapped.setdefault(str(component_type), component)
    return mapped


def _component_text(
    components: dict[str, dict[str, Any]],
    *types: str,
    short: bool = False,
) -> str:
    key = "shortText" if short else "longText"
    for component_type in types:
        value = _clean((components.get(component_type) or {}).get(key))
        if value:
            return value
    return ""


def _map_property_type(primary_type: str, types: list[str]) -> tuple[str, str, str]:
    candidates = [primary_type, *types]
    seen: set[str] = set()

    for google_type in candidates:
        google_type = _clean(google_type)
        if not google_type or google_type in seen:
            continue
        seen.add(google_type)

        mapped = GOOGLE_TYPE_TO_PROPERTY_TYPE.get(google_type)
        if mapped:
            return mapped, "mapped", google_type

        if google_type.endswith("_restaurant"):
            return "restaurant", "mapped", google_type
        if google_type.endswith("_cafe") or google_type.endswith("_coffee_shop"):
            return "cafe", "mapped", google_type
        if google_type.endswith("_hotel"):
            return "hotel", "mapped", google_type

    return "point_of_interest", "unmapped", primary_type or (types[0] if types else "")


def normalize_place_details(place: dict[str, Any]) -> dict[str, Any]:
    place_id = _clean(place.get("id"))
    display_name = _clean((place.get("displayName") or {}).get("text"))
    formatted_address = _clean(place.get("formattedAddress"))
    components = _component_map(place.get("addressComponents") or [])
    location = place.get("location") or {}
    types = [_clean(value) for value in (place.get("types") or []) if _clean(value)]
    primary_type = _clean(place.get("primaryType"))
    product_type, mapping_status, mapped_from = _map_property_type(primary_type, types)

    street_number = _component_text(components, "street_number")
    route = _component_text(components, "route")
    detail_jalan = " ".join(value for value in [street_number, route] if value).strip()
    if not detail_jalan:
        detail_jalan = _component_text(components, "premise", "subpremise")

    kecamatan = _component_text(
        components,
        "administrative_area_level_3",
        "sublocality_level_1",
        "locality",
    )
    kabupaten = _component_text(
        components,
        "administrative_area_level_2",
        "locality",
    )
    provinsi = _component_text(components, "administrative_area_level_1")
    kode_pos = _component_text(components, "postal_code")

    phone = _clean(place.get("internationalPhoneNumber")) or _clean(place.get("nationalPhoneNumber"))
    google_type_label = _clean((place.get("googleMapsTypeLabel") or {}).get("text"))
    if not google_type_label:
        google_type_label = _clean((place.get("primaryTypeDisplayName") or {}).get("text"))

    warnings: list[str] = []
    if mapping_status == "unmapped":
        warnings.append(
            f"Kategori Google '{primary_type or mapped_from or 'unknown'}' belum memiliki mapping; "
            "Tipe Produk diisi sebagai Point of Interest."
        )
    if not kecamatan:
        warnings.append("Kecamatan tidak ditemukan secara otomatis.")
    if not kabupaten:
        warnings.append("Kabupaten tidak ditemukan secara otomatis.")
    if not provinsi:
        warnings.append("Provinsi tidak ditemukan secara otomatis.")
    if not formatted_address:
        warnings.append("Alamat lengkap tidak tersedia dari Google Places.")
    if not place.get("location"):
        warnings.append("Koordinat tidak tersedia dari Google Places.")
    if place.get("movedPlaceId"):
        warnings.append("Google menandai tempat ini telah pindah. Periksa Place ID pengganti sebelum menyimpan.")

    return {
        "nama_tempat": display_name,
        "tipe_produk": product_type if product_type in PROPERTY_TYPES else "point_of_interest",
        "no_telp": phone,
        "url_website": _clean(place.get("websiteUri")),
        "alamat_lengkap": formatted_address,
        "detail_jalan": detail_jalan,
        "kecamatan": kecamatan,
        "kabupaten": kabupaten,
        "provinsi": provinsi or "Bali",
        "kode_pos": kode_pos,
        "latitude": location.get("latitude"),
        "longitude": location.get("longitude"),
        "place_id": place_id,
        "google_maps_url": _clean(place.get("googleMapsUri")),
        "business_status": _clean(place.get("businessStatus")) or "OPERATIONAL",
        "rating": place.get("rating"),
        "user_ratings_total": place.get("userRatingCount"),
        "google_primary_type": primary_type,
        "google_types": types,
        "google_type_label": google_type_label,
        "category_mapping_status": mapping_status,
        "category_mapped_from": mapped_from,
        "moved_place_id": _clean(place.get("movedPlaceId")),
        "warnings": warnings,
    }


async def fetch_google_place_details(place_id: str) -> dict[str, Any]:
    place_id = _clean(place_id)
    if not place_id:
        raise GooglePlacesImportError("Google Place ID wajib diisi.", status_code=400)
    if len(place_id) > 255:
        raise GooglePlacesImportError("Google Place ID tidak valid.", status_code=400)

    api_key = _clean(settings.GOOGLE_MAPS_API_KEY)
    if not api_key:
        raise GooglePlacesImportError(
            "GOOGLE_MAPS_API_KEY belum dikonfigurasi di server.",
            status_code=503,
        )

    url = f"https://places.googleapis.com/v1/places/{quote(place_id, safe='')}"
    headers = {
        "X-Goog-Api-Key": api_key,
        "X-Goog-FieldMask": PLACE_DETAILS_FIELD_MASK,
        "Accept": "application/json",
    }
    params = {"languageCode": "id", "regionCode": "ID"}

    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(10.0)) as client:
            response = await client.get(url, headers=headers, params=params)
    except httpx.TimeoutException as exc:
        raise GooglePlacesImportError("Google Places API timeout. Coba lagi.") from exc
    except httpx.HTTPError as exc:
        logger.exception("Google Places request failed")
        raise GooglePlacesImportError("Gagal menghubungi Google Places API.") from exc

    if response.status_code == 404:
        raise GooglePlacesImportError("Google Place ID tidak ditemukan.", status_code=404)
    if response.status_code >= 400:
        message = "Google Places API menolak permintaan."
        try:
            payload = response.json()
            api_message = _clean((payload.get("error") or {}).get("message"))
            if api_message:
                message = api_message
        except ValueError:
            pass
        logger.warning("Google Places API error status=%s body=%s", response.status_code, response.text[:500])
        raise GooglePlacesImportError(message, status_code=502)

    try:
        place = response.json()
    except ValueError as exc:
        raise GooglePlacesImportError("Respons Google Places API tidak valid.") from exc

    normalized = normalize_place_details(place)
    if not normalized["nama_tempat"]:
        raise GooglePlacesImportError("Nama tempat tidak tersedia pada Google Place tersebut.")
    return normalized
