from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from bson import ObjectId
from fastapi import HTTPException

from app.core.database import get_collection


FINAL_ITEM_STATUSES = {"completed", "skipped"}
VALID_ITEM_STATUSES = {"pending", "arrived", "completed", "skipped"}


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


class DriverItineraryService:
    """Driver-facing itinerary operations for tour/custom package jobs.

    The service is intentionally backward-compatible:
    - If a booking already has itinerary_snapshot, it uses that.
    - If a booking only has selected_destinations/destinations, it builds and saves
      a simple snapshot on first read.
    - It never reads live package data as the driver source of truth.
    """

    @staticmethod
    def _to_str(value: Any) -> Any:
        if isinstance(value, ObjectId):
            return str(value)
        if isinstance(value, datetime):
            return value.isoformat()
        if isinstance(value, list):
            return [DriverItineraryService._to_str(item) for item in value]
        if isinstance(value, dict):
            return {key: DriverItineraryService._to_str(item) for key, item in value.items()}
        return value

    @staticmethod
    def _as_float(value: Any, default: float | None = 0.0) -> float | None:
        try:
            if value in (None, ""):
                return default
            return float(value)
        except (TypeError, ValueError):
            return default

    @staticmethod
    def _as_int(value: Any, default: int = 0) -> int:
        try:
            if value in (None, ""):
                return default
            return int(float(value))
        except (TypeError, ValueError):
            return default

    @staticmethod
    def _slug(value: Any, fallback: str) -> str:
        text = str(value or fallback).strip().lower()
        text = re.sub(r"[^a-z0-9]+", "_", text).strip("_")
        return text or fallback

    @staticmethod
    def _coordinates(value: Any) -> tuple[float | None, float | None]:
        """Return lat/lng from common Mongo/GeoJSON/dict shapes.

        GeoJSON arrays in the repo usually store [lng, lat]. Dicts may store
        lat/lng directly.
        """
        if isinstance(value, dict):
            nested = value.get("coordinates")
            if nested is not None:
                return DriverItineraryService._coordinates(nested)
            lat = DriverItineraryService._as_float(value.get("lat") or value.get("latitude"), None)
            lng = DriverItineraryService._as_float(value.get("lng") or value.get("longitude"), None)
            return lat, lng
        if isinstance(value, (list, tuple)) and len(value) >= 2:
            lng = DriverItineraryService._as_float(value[0], None)
            lat = DriverItineraryService._as_float(value[1], None)
            return lat, lng
        return None, None

    @staticmethod
    def _location_from_point(point: dict[str, Any] | None, fallback_name: str = "") -> dict[str, Any]:
        point = point or {}
        coords = (
            point.get("coordinates")
            or point.get("koordinat")
            or point.get("location")
            or point.get("geo")
            or point
        )
        lat, lng = DriverItineraryService._coordinates(coords)
        address = point.get("address") or point.get("alamat") or {}
        if isinstance(address, dict):
            address_text = ", ".join(str(address.get(key) or "").strip() for key in ["kecamatan", "kabupaten", "provinsi"] if str(address.get(key) or "").strip())
        else:
            address_text = str(address or "")
        return {
            "name": point.get("name") or point.get("label") or point.get("nama_tempat") or fallback_name,
            "address": address_text,
            "lat": lat,
            "lng": lng,
            "place_id": point.get("place_id") or "",
        }

    @staticmethod
    def _pickup_point(booking: dict[str, Any]) -> dict[str, Any]:
        request_details = booking.get("request_details") or {}
        route = booking.get("route") or {}
        pickup = route.get("pickup") or booking.get("pickup") or booking.get("pickup_location") or {}
        if not pickup:
            pickup = {
                "name": request_details.get("pickup_name") or "Hotel Pickup",
                "address": request_details.get("pickup_address") or "",
                "lat": request_details.get("pickup_lat"),
                "lng": request_details.get("pickup_lng"),
            }
        if isinstance(pickup, dict) and pickup.get("coordinates"):
            return pickup
        return pickup if isinstance(pickup, dict) else {}

    @staticmethod
    def _dropoff_point(booking: dict[str, Any]) -> dict[str, Any]:
        request_details = booking.get("request_details") or {}
        route = booking.get("route") or {}
        dropoff = (
            route.get("destination")
            or route.get("dropoff")
            or booking.get("destination")
            or booking.get("dropoff")
            or booking.get("dropoff_location")
            or {}
        )
        if not dropoff and booking.get("same_as_pickup") is True:
            dropoff = DriverItineraryService._pickup_point(booking)
        if not dropoff:
            dropoff = {
                "name": request_details.get("destination_name") or "Back to Hotel",
                "address": request_details.get("destination_address") or "",
                "lat": request_details.get("destination_lat"),
                "lng": request_details.get("destination_lng"),
            }
        return dropoff if isinstance(dropoff, dict) else {}

    @staticmethod
    def _destination_sources(booking: dict[str, Any]) -> list[dict[str, Any]]:
        candidates = [
            booking.get("selected_destinations"),
            booking.get("destinations"),
            (booking.get("package") or {}).get("destinations") if isinstance(booking.get("package"), dict) else None,
        ]
        for candidate in candidates:
            if isinstance(candidate, list) and candidate:
                return [item for item in candidate if isinstance(item, dict)]
        return []

    @staticmethod
    def _snapshot_items_from_booking(booking: dict[str, Any]) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        sequence = 1

        pickup = DriverItineraryService._pickup_point(booking)
        pickup_location = DriverItineraryService._location_from_point(pickup, "Hotel Pickup")
        if pickup_location.get("name") or pickup_location.get("address"):
            items.append(
                {
                    "id": "pickup_1",
                    "day": 1,
                    "sequence": sequence,
                    "type": "pickup",
                    "title": pickup_location.get("name") or "Hotel Pickup",
                    "description": "Pickup customer before starting the itinerary.",
                    "location": pickup_location,
                    "estimated_duration_minutes": 30,
                    "status": "pending",
                    "is_required": True,
                }
            )
            sequence += 1

        for destination in DriverItineraryService._destination_sources(booking):
            title = destination.get("title") or destination.get("name") or destination.get("nama_tempat") or destination.get("slug") or f"Stop {sequence}"
            slug = DriverItineraryService._slug(destination.get("slug") or title, f"stop_{sequence}")
            duration = DriverItineraryService._as_int(
                destination.get("estimated_duration_minutes")
                or destination.get("estimated_stop_minutes")
                or destination.get("visit_duration_minutes"),
                60,
            )
            items.append(
                {
                    "id": f"stop_{sequence}_{slug}",
                    "day": DriverItineraryService._as_int(destination.get("day"), 1),
                    "sequence": sequence,
                    "type": destination.get("type") or destination.get("tipe_produk") or "destination",
                    "title": title,
                    "description": destination.get("description") or "",
                    "location": DriverItineraryService._location_from_point(destination, title),
                    "estimated_duration_minutes": duration,
                    "status": str(destination.get("status") or "pending").lower(),
                    "is_required": destination.get("is_required", False),
                    "source": {
                        "source": destination.get("source") or "properties",
                        "id": destination.get("id") or destination.get("_id") or "",
                        "slug": destination.get("slug") or "",
                    },
                }
            )
            sequence += 1

        dropoff = DriverItineraryService._dropoff_point(booking)
        dropoff_location = DriverItineraryService._location_from_point(dropoff, "Back to Hotel")
        if dropoff_location.get("name") or dropoff_location.get("address"):
            items.append(
                {
                    "id": f"dropoff_{sequence}",
                    "day": 1,
                    "sequence": sequence,
                    "type": "dropoff",
                    "title": dropoff_location.get("name") or "Back to Hotel",
                    "description": "Final drop-off after itinerary is completed.",
                    "location": dropoff_location,
                    "estimated_duration_minutes": 30,
                    "status": "pending",
                    "is_required": True,
                }
            )

        return items

    @staticmethod
    def _normalize_snapshot(booking: dict[str, Any]) -> tuple[dict[str, Any], bool]:
        snapshot = booking.get("itinerary_snapshot") or {}
        changed = False
        if isinstance(snapshot, list):
            snapshot = {"items": snapshot}
            changed = True
        if not isinstance(snapshot, dict):
            snapshot = {}
            changed = True

        items = snapshot.get("items") or []
        if not isinstance(items, list) or not items:
            items = DriverItineraryService._snapshot_items_from_booking(booking)
            snapshot = {
                "source": "generated_from_booking",
                "source_booking_type": booking.get("booking_type") or booking.get("service_type") or booking.get("module"),
                "generated_at": now_utc(),
                "items": items,
            }
            changed = True

        normalized_items: list[dict[str, Any]] = []
        for index, raw_item in enumerate(items, start=1):
            if not isinstance(raw_item, dict):
                continue
            item = dict(raw_item)
            if not item.get("id"):
                item["id"] = f"item_{index}"
                changed = True
            if not item.get("sequence"):
                item["sequence"] = index
                changed = True
            if not item.get("day"):
                item["day"] = 1
                changed = True
            status = str(item.get("status") or "pending").lower()
            if status not in VALID_ITEM_STATUSES:
                status = "pending"
                changed = True
            item["status"] = status
            if "location" not in item or not isinstance(item.get("location"), dict):
                item["location"] = DriverItineraryService._location_from_point(item, item.get("title") or f"Stop {index}")
                changed = True
            normalized_items.append(item)

        snapshot["items"] = normalized_items
        snapshot["progress"] = DriverItineraryService._progress(normalized_items)
        return snapshot, changed

    @staticmethod
    def _progress(items: list[dict[str, Any]]) -> dict[str, Any]:
        total = len(items)
        completed = sum(1 for item in items if item.get("status") == "completed")
        skipped = sum(1 for item in items if item.get("status") == "skipped")
        arrived = sum(1 for item in items if item.get("status") == "arrived")
        pending = sum(1 for item in items if item.get("status") == "pending")
        current_item = next((item for item in items if item.get("status") not in FINAL_ITEM_STATUSES), None)
        return {
            "total": total,
            "completed": completed,
            "skipped": skipped,
            "arrived": arrived,
            "pending": pending,
            "done": completed + skipped,
            "is_completed": total > 0 and completed + skipped >= total,
            "current_item_id": current_item.get("id") if current_item else None,
        }

    @staticmethod
    async def _get_assigned_booking(driver_id: str, booking_id: str) -> tuple[ObjectId, ObjectId, dict[str, Any]]:
        if not ObjectId.is_valid(str(driver_id)) or not ObjectId.is_valid(str(booking_id)):
            raise HTTPException(status_code=400, detail="Invalid IDs")
        driver_oid = ObjectId(str(driver_id))
        booking_oid = ObjectId(str(booking_id))
        booking = await get_collection("bookings").find_one({"_id": booking_oid, "driver_id": driver_oid})
        if not booking:
            raise HTTPException(status_code=404, detail="Booking not found or not assigned to you")
        return driver_oid, booking_oid, booking

    @staticmethod
    async def get_itinerary(driver_id: str, booking_id: str) -> dict[str, Any]:
        _, booking_oid, booking = await DriverItineraryService._get_assigned_booking(driver_id, booking_id)
        snapshot, changed = DriverItineraryService._normalize_snapshot(booking)
        if changed:
            await get_collection("bookings").update_one(
                {"_id": booking_oid},
                {"$set": {"itinerary_snapshot": snapshot, "updated_at": now_utc()}},
            )

        items = snapshot.get("items") or []
        progress = DriverItineraryService._progress(items)
        return DriverItineraryService._to_str(
            {
                "booking_id": booking_oid,
                "booking_code": booking.get("booking_code") or booking.get("code"),
                "service_type": booking.get("service_type") or booking.get("booking_type") or booking.get("module"),
                "status": booking.get("status"),
                "trip_status": booking.get("trip_status") or booking.get("status"),
                "itinerary_status": booking.get("itinerary_status") or ("completed" if progress["is_completed"] else "in_progress" if progress["done"] or progress["arrived"] else "not_started"),
                "progress": progress,
                "items": items,
            }
        )

    @staticmethod
    async def update_item_status(
        driver_id: str,
        booking_id: str,
        item_id: str,
        status: str,
        *,
        note: str = "",
        reason: str = "",
        lat: float | None = None,
        lng: float | None = None,
    ) -> dict[str, Any]:
        status = str(status or "").strip().lower()
        if status not in {"arrived", "completed", "skipped"}:
            raise HTTPException(status_code=400, detail="Invalid itinerary item status")
        if status == "skipped" and not (reason or note):
            raise HTTPException(status_code=400, detail="Skip reason or note is required")

        driver_oid, booking_oid, booking = await DriverItineraryService._get_assigned_booking(driver_id, booking_id)
        snapshot, _ = DriverItineraryService._normalize_snapshot(booking)
        items = snapshot.get("items") or []
        now = now_utc()
        found_item: dict[str, Any] | None = None

        for item in items:
            if str(item.get("id") or item.get("sequence")) != str(item_id):
                continue
            item["status"] = status
            item["updated_at"] = now
            item[f"{status}_at"] = now
            if note:
                item["note"] = note
            if reason:
                item["reason"] = reason
                if status == "skipped":
                    item["skip_reason"] = reason
            if lat is not None and lng is not None:
                item[f"{status}_location"] = {"lat": lat, "lng": lng}
            found_item = item
            break

        if not found_item:
            raise HTTPException(status_code=404, detail="Itinerary item not found")

        progress = DriverItineraryService._progress(items)
        snapshot["items"] = items
        snapshot["progress"] = progress
        snapshot["updated_at"] = now

        itinerary_status = "completed" if progress["is_completed"] else "in_progress"
        await get_collection("bookings").update_one(
            {"_id": booking_oid, "driver_id": driver_oid},
            {
                "$set": {
                    "itinerary_snapshot": snapshot,
                    "itinerary_status": itinerary_status,
                    "updated_at": now,
                }
            },
        )

        await get_collection("booking_itinerary_logs").insert_one(
            {
                "booking_id": booking_oid,
                "driver_id": driver_oid,
                "item_id": str(found_item.get("id")),
                "sequence": found_item.get("sequence"),
                "action": status,
                "note": note or "",
                "reason": reason or "",
                "location": {"lat": lat, "lng": lng} if lat is not None and lng is not None else None,
                "created_at": now,
            }
        )

        return await DriverItineraryService.get_itinerary(driver_id, booking_id)
