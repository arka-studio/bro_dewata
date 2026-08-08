from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from bson import ObjectId
from pymongo.errors import BulkWriteError, DuplicateKeyError

from app.core.database import get_collection

LOCK_COLLECTION = "rental_unit_locks"
ACTIVE_LOCK_STATUSES = ["held", "confirmed", "active"]
RELEASED_LOCK_STATUSES = ["released", "completed"]
DEFAULT_HOLD_MINUTES = 30
_INDEXES_INITIALIZED = False


@dataclass
class RentalPeriod:
    start_date: date
    end_date: date
    start_time: str = ""
    end_time: str = ""


class RentalAvailabilityError(ValueError):
    pass


class RentalAvailabilityConflict(RentalAvailabilityError):
    def __init__(self, message: str, conflicting_dates: list[str] | None = None):
        super().__init__(message)
        self.conflicting_dates = conflicting_dates or []


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _parse_date(value: str | date | datetime | None, field_name: str) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value or "").strip()
    if not text:
        raise RentalAvailabilityError(f"{field_name} is required")
    try:
        return date.fromisoformat(text[:10])
    except Exception as exc:
        raise RentalAvailabilityError(f"{field_name} must use YYYY-MM-DD format") from exc


def parse_rental_period(
    *,
    start_date: str | date | datetime | None,
    end_date: str | date | datetime | None,
    start_time: str | None = None,
    end_time: str | None = None,
) -> RentalPeriod:
    start = _parse_date(start_date, "start_date")
    end = _parse_date(end_date, "end_date")
    if end < start:
        raise RentalAvailabilityError("end_date must be the same as or after start_date")
    return RentalPeriod(start_date=start, end_date=end, start_time=str(start_time or ""), end_time=str(end_time or ""))


def rental_blocked_dates(period: RentalPeriod, *, include_return_day: bool = True) -> list[str]:
    if period.end_date < period.start_date:
        raise RentalAvailabilityError("Invalid rental period")

    last_day = period.end_date if include_return_day else period.end_date - timedelta(days=1)
    if last_day < period.start_date:
        last_day = period.start_date

    days: list[str] = []
    cursor = period.start_date
    while cursor <= last_day:
        days.append(cursor.isoformat())
        cursor += timedelta(days=1)
    return days


def rental_days(period: RentalPeriod, *, include_return_day: bool = True) -> int:
    return len(rental_blocked_dates(period, include_return_day=include_return_day))


async def initialize_rental_availability_indexes() -> None:
    global _INDEXES_INITIALIZED
    locks = get_collection(LOCK_COLLECTION)
    try:
        await locks.drop_index("unique_active_rental_unit_date")
    except Exception:
        pass
    await locks.create_index("unit_slug")
    await locks.create_index("booking_id")
    await locks.create_index("booking_code")
    await locks.create_index("status")
    await locks.create_index("hold_expires_at")
    await locks.create_index([("unit_slug", 1), ("date", 1), ("status", 1)])
    _INDEXES_INITIALIZED = True


async def ensure_rental_availability_indexes() -> None:
    if not _INDEXES_INITIALIZED:
        await initialize_rental_availability_indexes()


async def _sync_booking_availability_status(
    *,
    booking_id: str | ObjectId,
    status: str,
    now: datetime | None = None,
    reason: str | None = None,
    clear_hold_expiry: bool = False,
) -> None:
    if not ObjectId.is_valid(str(booking_id)):
        return
    now = now or now_utc()
    set_values: dict[str, Any] = {
        "availability.lock_status": status,
        "availability.updated_at": now,
        "updated_at": now,
    }
    if reason:
        set_values["availability.status_reason"] = reason
    if clear_hold_expiry:
        set_values["availability.hold_expires_at"] = None
    if status == "released":
        set_values["availability.released_at"] = now
        set_values["availability.release_reason"] = reason or "released"
    if status == "completed":
        set_values["availability.completed_at"] = now
    await get_collection("bookings").update_one({"_id": ObjectId(str(booking_id))}, {"$set": set_values})


async def cleanup_expired_holds(*, reference_time: datetime | None = None) -> int:
    await ensure_rental_availability_indexes()
    now = reference_time or now_utc()
    expired = await get_collection(LOCK_COLLECTION).find(
        {
            "status": "held",
            "hold_expires_at": {"$lt": now},
        },
        {"booking_id": 1},
    ).to_list(length=500)
    result = await get_collection(LOCK_COLLECTION).update_many(
        {
            "status": "held",
            "hold_expires_at": {"$lt": now},
        },
        {
            "$set": {
                "status": "released",
                "release_reason": "hold_expired",
                "released_at": now,
                "updated_at": now,
            }
        },
    )
    booking_ids = {doc.get("booking_id") for doc in expired if doc.get("booking_id")}
    for booking_id in booking_ids:
        await _sync_booking_availability_status(
            booking_id=booking_id,
            status="released",
            now=now,
            reason="hold_expired",
            clear_hold_expiry=True,
        )
    return int(result.modified_count or 0)


async def unavailable_dates(unit_slug: str, dates: list[str], fleet_quantity: int = 1) -> list[str]:
    if not dates:
        return []
    await cleanup_expired_holds()
    max_stock = max(1, int(fleet_quantity or 1))
    pipeline = [
        {
            "$match": {
                "unit_slug": unit_slug,
                "date": {"$in": dates},
                "status": {"$in": ACTIVE_LOCK_STATUSES},
            }
        },
        {
            "$group": {
                "_id": "$date",
                "count": {"$sum": 1},
            }
        },
        {
            "$match": {
                "count": {"$gte": max_stock},
            }
        },
    ]
    cursor = get_collection(LOCK_COLLECTION).aggregate(pipeline)
    docs = await cursor.to_list(length=len(dates))
    return sorted({str(doc.get("_id")) for doc in docs if doc.get("_id")})


async def calendar_unavailable_dates(unit_slug: str, start: date, end: date, fleet_quantity: int = 1) -> list[str]:
    if end < start:
        raise RentalAvailabilityError("end must be after start")
    await cleanup_expired_holds()
    max_stock = max(1, int(fleet_quantity or 1))
    pipeline = [
        {
            "$match": {
                "unit_slug": unit_slug,
                "date": {"$gte": start.isoformat(), "$lte": end.isoformat()},
                "status": {"$in": ACTIVE_LOCK_STATUSES},
            }
        },
        {
            "$group": {
                "_id": "$date",
                "count": {"$sum": 1},
            }
        },
        {
            "$match": {
                "count": {"$gte": max_stock},
            }
        },
    ]
    cursor = get_collection(LOCK_COLLECTION).aggregate(pipeline)
    docs = await cursor.to_list(length=500)
    return sorted({str(doc.get("_id")) for doc in docs if doc.get("_id")})


async def check_unit_available(unit_slug: str, dates: list[str], fleet_quantity: int = 1) -> bool:
    return not bool(await unavailable_dates(unit_slug, dates, fleet_quantity=fleet_quantity))


async def hold_unit_dates(
    *,
    unit_slug: str,
    unit_name: str,
    dates: list[str],
    fleet_quantity: int = 1,
    customer_uid: str | None = None,
    hold_minutes: int = DEFAULT_HOLD_MINUTES,
    source: str = "public_rental",
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if not unit_slug:
        raise RentalAvailabilityError("unit_slug is required")
    if not dates:
        raise RentalAvailabilityError("At least one rental date is required")

    await cleanup_expired_holds()

    conflicts = await unavailable_dates(unit_slug, dates, fleet_quantity=fleet_quantity)
    if conflicts:
        raise RentalAvailabilityConflict(
            f"The selected rental group ({unit_name}) is fully booked for dates: {', '.join(conflicts)}",
            conflicting_dates=conflicts,
        )

    request_id = uuid4().hex
    now = now_utc()
    hold_expires_at = now + timedelta(minutes=hold_minutes)
    docs = [
        {
            "unit_slug": unit_slug,
            "unit_name": unit_name,
            "date": date_value,
            "status": "held",
            "hold_expires_at": hold_expires_at,
            "customer_uid": customer_uid,
            "source": source,
            "request_id": request_id,
            "metadata": metadata or {},
            "created_at": now,
            "updated_at": now,
        }
        for date_value in dates
    ]

    try:
        await get_collection(LOCK_COLLECTION).insert_many(docs, ordered=True)
    except (DuplicateKeyError, BulkWriteError) as exc:
        await get_collection(LOCK_COLLECTION).delete_many({"request_id": request_id})
        conflicts = await unavailable_dates(unit_slug, dates, fleet_quantity=fleet_quantity)
        raise RentalAvailabilityConflict(
            "This vehicle group is no longer available for the selected dates.",
            conflicts,
        ) from exc

    return {
        "request_id": request_id,
        "unit_slug": unit_slug,
        "unit_name": unit_name,
        "dates": dates,
        "status": "held",
        "hold_expires_at": hold_expires_at,
    }


async def attach_locks_to_booking(
    *,
    request_id: str,
    booking_id: str | ObjectId,
    booking_code: str,
) -> int:
    if not request_id:
        return 0
    now = now_utc()
    booking_ref: Any = ObjectId(str(booking_id)) if ObjectId.is_valid(str(booking_id)) else str(booking_id)
    result = await get_collection(LOCK_COLLECTION).update_many(
        {"request_id": request_id, "status": "held"},
        {
            "$set": {
                "booking_id": booking_ref,
                "booking_code": booking_code,
                "updated_at": now,
            }
        },
    )
    return int(result.modified_count or 0)


async def set_booking_locks_status(
    *,
    booking_id: str | ObjectId,
    status: str,
    reason: str | None = None,
    clear_hold_expiry: bool = False,
) -> int:
    if not ObjectId.is_valid(str(booking_id)):
        return 0
    await ensure_rental_availability_indexes()
    now = now_utc()
    set_values: dict[str, Any] = {"status": status, "updated_at": now}
    if reason:
        set_values["status_reason"] = reason
    if status == "released":
        set_values["released_at"] = now
        set_values["release_reason"] = reason or "released"
    if status == "completed":
        set_values["completed_at"] = now
    if clear_hold_expiry:
        set_values["hold_expires_at"] = None

    result = await get_collection(LOCK_COLLECTION).update_many(
        {"booking_id": ObjectId(str(booking_id)), "status": {"$in": ACTIVE_LOCK_STATUSES + ["released"]}},
        {"$set": set_values},
    )
    await _sync_booking_availability_status(
        booking_id=booking_id,
        status=status,
        now=now,
        reason=reason,
        clear_hold_expiry=clear_hold_expiry,
    )
    return int(result.modified_count or 0)


async def confirm_booking_locks(booking_id: str | ObjectId) -> int:
    return await set_booking_locks_status(booking_id=booking_id, status="confirmed", reason="booking_confirmed", clear_hold_expiry=True)


async def activate_booking_locks(booking_id: str | ObjectId) -> int:
    return await set_booking_locks_status(booking_id=booking_id, status="active", reason="rental_active", clear_hold_expiry=True)


async def complete_booking_locks(booking_id: str | ObjectId) -> int:
    return await set_booking_locks_status(booking_id=booking_id, status="completed", reason="rental_completed", clear_hold_expiry=True)


async def release_booking_locks(booking_id: str | ObjectId, *, reason: str = "released") -> int:
    return await set_booking_locks_status(booking_id=booking_id, status="released", reason=reason, clear_hold_expiry=True)


async def release_request_locks(request_id: str, *, reason: str = "booking_create_failed") -> int:
    if not request_id:
        return 0
    await ensure_rental_availability_indexes()
    now = now_utc()
    result = await get_collection(LOCK_COLLECTION).update_many(
        {"request_id": request_id, "status": "held"},
        {
            "$set": {
                "status": "released",
                "release_reason": reason,
                "released_at": now,
                "hold_expires_at": None,
                "updated_at": now,
            }
        },
    )
    return int(result.modified_count or 0)


def lock_payload_for_booking(lock_result: dict[str, Any], period: RentalPeriod, *, include_return_day: bool = True) -> dict[str, Any]:
    hold_expires_at = lock_result.get("hold_expires_at")
    return {
        "unit_slug": lock_result.get("unit_slug"),
        "unit_name": lock_result.get("unit_name"),
        "start_date": period.start_date.isoformat(),
        "start_time": period.start_time,
        "end_date": period.end_date.isoformat(),
        "end_time": period.end_time,
        "blocked_dates": lock_result.get("dates") or [],
        "blocked_days": len(lock_result.get("dates") or []),
        "include_return_day": include_return_day,
        "lock_status": lock_result.get("status") or "held",
        "lock_request_id": lock_result.get("request_id"),
        "hold_expires_at": hold_expires_at.isoformat() if isinstance(hold_expires_at, datetime) else hold_expires_at,
    }
