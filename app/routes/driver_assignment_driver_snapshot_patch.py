from __future__ import annotations

from bson import ObjectId

from app.core.database import get_collection
from app.services import driver_assignment_service as _assignment


_ORIGINAL_DISPATCH_PAID_BOOKING = _assignment.dispatch_paid_booking
_ORIGINAL_ACCEPT_JOB = _assignment.accept_job


async def _sync_driver_aliases(booking_collection: str, booking_id: str | ObjectId) -> None:
    if not ObjectId.is_valid(str(booking_id)):
        return
    booking_oid = ObjectId(str(booking_id))
    bookings = get_collection(booking_collection or "bookings")
    booking = await bookings.find_one({"_id": booking_oid}, {"driver_snapshot": 1, "driver_id": 1, "status": 1})
    if not booking:
        return

    driver_snapshot = booking.get("driver_snapshot") or {}
    if booking.get("driver_id") and driver_snapshot:
        await bookings.update_one(
            {"_id": booking_oid},
            {"$set": {"driver": driver_snapshot, "assigned_driver": driver_snapshot}},
        )
        return

    await bookings.update_one(
        {"_id": booking_oid},
        {"$unset": {"driver": "", "assigned_driver": ""}},
    )


async def dispatch_paid_booking_with_driver_aliases(booking_collection: str, booking_id: str | ObjectId) -> dict:
    result = await _ORIGINAL_DISPATCH_PAID_BOOKING(booking_collection, booking_id)
    await _sync_driver_aliases(booking_collection, booking_id)
    return result


async def accept_job_with_driver_aliases(driver_id: str, booking_id: str) -> dict:
    result = await _ORIGINAL_ACCEPT_JOB(driver_id, booking_id)
    if result.get("ok"):
        await _sync_driver_aliases("bookings", booking_id)
    return result


_assignment.dispatch_paid_booking = dispatch_paid_booking_with_driver_aliases
_assignment.accept_job = accept_job_with_driver_aliases
