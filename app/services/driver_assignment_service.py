from __future__ import annotations

import asyncio
import contextlib
from datetime import datetime, timedelta, timezone
from typing import Any

from bson import ObjectId
from pymongo import ReturnDocument

from app.core.database import get_collection, get_database
from app.services.driver_notification_service import send_driver_job_offer_notification


OFFER_TTL_SECONDS = 120
POLL_INTERVAL_SECONDS = 5
ACTIVE_JOB_STATUSES = {"assigned", "accepted", "on_the_way", "arrived", "trip_started", "on_trip"}
SCHEDULED_JOB_STATUSES = {"assigned", "accepted", "confirmed"}
RIDE_IN_PROGRESS_STATUSES = {"on_the_way", "arrived", "trip_started", "on_trip"}
PRE_JOB_BLOCK_HOURS = 12
POST_JOB_COOLDOWN_HOURS = 2
ASSIGNABLE_SERVICE_TYPES = {"airport_transfer", "private_drop_off"}
DRIVER_SEARCH_STOPPED_STATUSES = {"no_driver_available", "cancelled", "completed"}

# Important state model:
# - While an offer is ringing, booking stays await_driver/awaiting_driver and has no driver_id.
# - Only after Accept succeeds does booking become assigned and driver_id get written.
OFFERABLE_BOOKING_STATUSES = {"awaiting_driver", "await_driver"}
OFFERABLE_ASSIGNMENT_STATUS = "offered"
ACCEPTED_ASSIGNMENT_STATUS = "accepted"
STALE_OFFER_STATUS = "invalid"

_timeout_worker_task: asyncio.Task | None = None


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _parse_datetime(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return _ensure_utc(value)
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return _ensure_utc(parsed)


def _booking_pickup_at(booking: dict[str, Any]) -> datetime | None:
    schedule = booking.get("schedule") or {}
    request_details = booking.get("request_details") or {}
    direct_value = _first_present(
        booking.get("scheduled_time"),
        schedule.get("pickup_datetime"),
        request_details.get("pickup_datetime"),
    )
    parsed = _parse_datetime(direct_value)
    if parsed:
        return parsed

    date_value = str(_first_present(request_details.get("date"), schedule.get("date"), default="")).strip()
    time_value = str(_first_present(request_details.get("time"), schedule.get("time"), default="")).strip() or "00:00"
    if not date_value:
        return None
    try:
        time_part = time_value if len(time_value) > 5 else f"{time_value}:00"
        # Transportation schedules are entered in Bali local time.
        return datetime.fromisoformat(f"{date_value}T{time_part}+08:00").astimezone(timezone.utc)
    except ValueError:
        return None


def is_booking_pickup_past(booking: dict[str, Any], *, at: datetime | None = None) -> bool:
    """Return whether a booking's pickup schedule has already elapsed."""
    pickup_at = _booking_pickup_at(booking)
    if pickup_at is None:
        return False
    return pickup_at <= _ensure_utc(at or now_utc())


def _service_type(booking: dict[str, Any]) -> str:
    return str(booking.get("service_type") or booking.get("module") or "").strip()


def _booking_code(booking: dict[str, Any]) -> str:
    return str(booking.get("booking_code") or booking.get("code") or booking.get("_id") or "-")


def _serialize_value(value: Any) -> Any:
    if isinstance(value, ObjectId):
        return str(value)
    if isinstance(value, datetime):
        return _ensure_utc(value).isoformat()
    if isinstance(value, list):
        return [_serialize_value(item) for item in value]
    if isinstance(value, dict):
        return {key: _serialize_value(item) for key, item in value.items()}
    return value


def _first_present(*values: Any, default: Any = None) -> Any:
    for value in values:
        if value not in (None, ""):
            return value
    return default


def _same_object_id(left: Any, right: Any) -> bool:
    if not left or not right:
        return False
    return str(left) == str(right)


def _is_blank_driver_id(value: Any) -> bool:
    return value in (None, "")


def _driver_unassigned_query() -> list[dict[str, Any]]:
    return [
        {"driver_id": {"$exists": False}},
        {"driver_id": None},
        {"driver_id": ""},
    ]


def build_job_preview(booking: dict[str, Any]) -> dict[str, Any]:
    """Build a driver-safe job preview before the driver accepts an offer."""
    request_details = booking.get("request_details") or {}
    route = booking.get("route") or {}
    pickup = route.get("pickup") or booking.get("pickup") or {}
    destination = route.get("destination") or booking.get("destination") or {}
    schedule = booking.get("schedule") or {}
    passengers = booking.get("passengers") or {}
    selected_vehicle = booking.get("selected_vehicle") or {}
    pricing = booking.get("pricing") or booking.get("price") or {}

    return _serialize_value(
        {
            "booking_id": booking.get("_id"),
            "booking_code": _booking_code(booking),
            "service_type": _service_type(booking),
            "status": "offered",
            "booking_status": booking.get("status"),
            "route": {
                "pickup_name": _first_present(pickup.get("name"), request_details.get("pickup_name"), default="Pickup"),
                "pickup_address": _first_present(pickup.get("address"), request_details.get("pickup_address"), default=""),
                "destination_name": _first_present(destination.get("name"), request_details.get("destination_name"), default="Destination"),
                "destination_address": _first_present(destination.get("address"), request_details.get("destination_address"), default=""),
                "distance_text": _first_present(route.get("distance_text"), request_details.get("distance_text"), default=""),
                "duration_text": _first_present(route.get("duration_text"), request_details.get("duration_text"), default=""),
            },
            "schedule": {
                "date": _first_present(request_details.get("date"), schedule.get("date"), default=""),
                "time": _first_present(request_details.get("time"), schedule.get("time"), default=""),
                "transfer_type": request_details.get("transfer_type"),
            },
            "passengers": {
                "adults": _first_present(request_details.get("adults"), passengers.get("adults"), default=0),
                "children": _first_present(request_details.get("children"), passengers.get("children"), default=0),
                "luggage": _first_present(request_details.get("luggage"), passengers.get("luggage"), default=0),
            },
            "vehicle": {
                "label": _first_present(selected_vehicle.get("label"), selected_vehicle.get("name"), default="Private Vehicle"),
                "tier_id": _first_present(selected_vehicle.get("tier_id"), selected_vehicle.get("tier"), default=""),
            },
            "pricing": {
                "currency": _first_present(pricing.get("currency"), default="IDR"),
                "estimated_total": _first_present(
                    pricing.get("total_estimate"),
                    pricing.get("estimated_total"),
                    pricing.get("total"),
                    pricing.get("final_amount"),
                    pricing.get("amount"),
                    default=0,
                ),
            },
        }
    )


def _driver_vehicle_label(driver: dict[str, Any]) -> str:
    vehicle = driver.get("vehicle") or {}
    parts = [vehicle.get("brand"), vehicle.get("model"), vehicle.get("color"), vehicle.get("plate_number")]
    return " ".join(str(part).strip() for part in parts if str(part or "").strip()) or "-"


def _driver_supports_service(driver: dict[str, Any], service_type: str) -> bool:
    if service_type not in ASSIGNABLE_SERVICE_TYPES:
        return False
    services = ((driver.get("vehicle") or {}).get("services") or {})
    return services.get(service_type) is True


def _driver_query(service_type: str) -> dict[str, Any]:
    return {
        "is_active": True,
        "is_online": True,
        "status": "approved",
        "verification_status": "approved",
        f"vehicle.services.{service_type}": True,
    }


async def initialize_assignment_indexes() -> None:
    offers = get_collection("driver_job_offers")
    await offers.create_index("booking_id")
    await offers.create_index("driver_id")
    await offers.create_index("status")
    await offers.create_index("expires_at")
    await offers.create_index([("booking_id", 1), ("status", 1)])
    await offers.create_index([("driver_id", 1), ("status", 1), ("expires_at", 1)])
    await offers.create_index([("driver_id", 1), ("status", 1), ("expires_at", 1), ("booking_id", 1)])
    await offers.create_index([("booking_id", 1), ("status", 1), ("driver_id", 1)])
    await offers.create_index([("booking_id", 1), ("driver_id", 1), ("search_cycle", 1)])

    bookings = get_collection("bookings")
    await bookings.create_index([("status", 1), ("driver_id", 1)])
    await bookings.create_index([("assignment.status", 1), ("assignment.current_offer_driver_id", 1)])

    states = get_collection("driver_assignment_state")
    await states.create_index("service_type", unique=True)

    drivers = get_collection("driver_users")
    await drivers.create_index("is_online")
    await drivers.create_index("vehicle.services.airport_transfer")
    await drivers.create_index("vehicle.services.private_drop_off")


async def _next_round(service_type: str) -> dict[str, Any]:
    states = get_collection("driver_assignment_state")
    return await states.find_one_and_update(
        {"service_type": service_type},
        {
            "$inc": {"round_number": 1},
            "$setOnInsert": {"service_type": service_type, "last_driver_id": None, "created_at": now_utc()},
            "$set": {"updated_at": now_utc()},
        },
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )


async def _set_last_driver(service_type: str, driver_id: ObjectId) -> None:
    await get_collection("driver_assignment_state").update_one(
        {"service_type": service_type},
        {"$set": {"last_driver_id": driver_id, "updated_at": now_utc()}},
        upsert=True,
    )


async def _driver_assignment_availability(driver_id: ObjectId, now: datetime | None = None) -> tuple[bool, str, datetime | None]:
    """Return availability using actual ride state, H-12, and actual completion cooldown."""
    now = _ensure_utc(now or now_utc())
    statuses = list(ACTIVE_JOB_STATUSES | {"confirmed", "completed"})
    jobs = await get_collection("bookings").find(
        {"driver_id": driver_id, "status": {"$in": statuses}}
    ).to_list(length=200)

    blocked_until: datetime | None = None
    for job in jobs:
        status = str(job.get("status") or "").strip().lower()
        if status in RIDE_IN_PROGRESS_STATUSES:
            return False, "ride_in_progress", None

        if status == "completed":
            completed_at = _parse_datetime(job.get("completed_at"))
            if not completed_at:
                continue
            cooldown_until = completed_at + timedelta(hours=POST_JOB_COOLDOWN_HOURS)
            if now < cooldown_until and (blocked_until is None or cooldown_until > blocked_until):
                blocked_until = cooldown_until
            continue

        if status in SCHEDULED_JOB_STATUSES:
            pickup_at = _booking_pickup_at(job)
            # Missing schedule is unsafe: the backend cannot prove the driver is outside H-12.
            if pickup_at is None:
                return False, "scheduled_job_time_missing", None
            if pickup_at <= now + timedelta(hours=PRE_JOB_BLOCK_HOURS):
                return False, "scheduled_job_within_12_hours", pickup_at

    if blocked_until:
        return False, "post_job_cooldown", blocked_until
    return True, "available", None


async def _driver_has_active_job(driver_id: ObjectId) -> bool:
    """Compatibility wrapper: now means unavailable, not merely having a future job."""
    available, _, _ = await _driver_assignment_availability(driver_id)
    return not available


def _assignment_cycle(booking: dict[str, Any]) -> int:
    try:
        return max(1, int((booking.get("assignment") or {}).get("search_cycle") or 1))
    except (TypeError, ValueError):
        return 1


async def _driver_already_offered(booking_id: ObjectId, driver_id: ObjectId, search_cycle: int) -> bool:
    query: dict[str, Any] = {"booking_id": booking_id, "driver_id": driver_id}
    if search_cycle <= 1:
        query["$or"] = [
            {"search_cycle": 1},
            {"search_cycle": {"$exists": False}},
            {"search_cycle": None},
        ]
    else:
        query["search_cycle"] = search_cycle
    return bool(await get_collection("driver_job_offers").find_one(query, {"_id": 1}))


def _excluded_driver_ids(booking: dict[str, Any]) -> set[str]:
    assignment = booking.get("assignment") or {}
    excluded = assignment.get("excluded_driver_ids") or []
    return {str(driver_id) for driver_id in excluded if driver_id}


async def _find_next_driver(booking: dict[str, Any], state: dict[str, Any]) -> dict[str, Any] | None:
    service_type = _service_type(booking)
    last_driver_id = state.get("last_driver_id")
    booking_id = booking["_id"]
    search_cycle = _assignment_cycle(booking)
    excluded_driver_ids = _excluded_driver_ids(booking)

    drivers = await get_collection("driver_users").find(_driver_query(service_type)).sort("created_at", 1).to_list(length=500)
    if not drivers:
        return None

    start_index = 0
    if last_driver_id:
        for index, driver in enumerate(drivers):
            if driver.get("_id") == last_driver_id:
                start_index = (index + 1) % len(drivers)
                break

    ordered_drivers = drivers[start_index:] + drivers[:start_index]
    for driver in ordered_drivers:
        driver_id = driver["_id"]
        if str(driver_id) in excluded_driver_ids:
            continue
        if not _driver_supports_service(driver, service_type):
            continue
        if await _driver_has_active_job(driver_id):
            continue
        if await _driver_already_offered(booking_id, driver_id, search_cycle):
            continue
        return driver

    return None


async def _mark_no_driver_available(bookings, booking_oid: ObjectId, reason: str) -> None:
    now = now_utc()
    await bookings.update_one(
        {"_id": booking_oid},
        {
            "$unset": {
                "driver_id": "",
                "driver_snapshot": "",
                "driver": "",
                "assigned_driver": "",
                "assignment.current_offer_id": "",
                "assignment.current_offer_driver_id": "",
                "assignment.current_offer_expires_at": "",
            },
            "$set": {
                "status": "no_driver_available",
                "assignment.status": "no_driver_available",
                "assignment.reason": reason,
                "assignment.search_stopped": True,
                "assignment.search_stopped_at": now,
                "assignment.updated_at": now,
                "updated_at": now,
            },
        },
    )


def _driver_snapshot(driver: dict[str, Any]) -> dict[str, Any]:
    return {"name": driver.get("name"), "phone": driver.get("phone"), "vehicle": driver.get("vehicle") or {}}


def _print_offer(booking: dict[str, Any], driver: dict[str, Any], expires_at: datetime, round_number: int) -> None:
    vehicle = driver.get("vehicle") or {}
    print(
        "[DriverAssignment] JOB OFFERED "
        f"booking={_booking_code(booking)} "
        f"service={_service_type(booking)} "
        f"round={round_number} "
        f"driver_id={driver.get('_id')} "
        f"name={driver.get('name') or '-'} "
        f"phone={driver.get('phone') or '-'} "
        f"is_online={driver.get('is_online')} "
        f"vehicle={_driver_vehicle_label(driver)} "
        f"tier={vehicle.get('tier_id') or '-'} "
        f"expires_at={expires_at.isoformat()}",
        flush=True,
    )


def _booking_offer_invalid_reason(offer: dict[str, Any], booking: dict[str, Any] | None, driver_oid: ObjectId, now: datetime) -> str | None:
    if offer.get("status") != "offered":
        return "offer_not_offered"
    expires_at = offer.get("expires_at")
    if isinstance(expires_at, datetime) and _ensure_utc(expires_at) <= now:
        return "offer_expired"
    if not booking:
        return "booking_not_found"

    booking_status = str(booking.get("status") or "").strip().lower()
    assignment = booking.get("assignment") or {}
    assignment_status = str(assignment.get("status") or "").strip().lower()

    if booking_status == "assigned":
        return "booking_already_assigned"
    if booking_status in {"accepted", "confirmed", "on_the_way", "arrived", "trip_started", "on_trip", "completed", "cancelled", "no_driver_available"}:
        return "booking_not_offerable"
    if booking_status not in OFFERABLE_BOOKING_STATUSES:
        return "booking_not_offerable"
    if not _is_blank_driver_id(booking.get("driver_id")):
        return "booking_already_assigned"
    if assignment_status != OFFERABLE_ASSIGNMENT_STATUS:
        return "assignment_not_offered"

    current_offer_id = assignment.get("current_offer_id")
    if current_offer_id and not _same_object_id(current_offer_id, offer.get("_id")):
        return "offer_not_current_for_booking"
    current_offer_driver_id = assignment.get("current_offer_driver_id")
    if current_offer_driver_id and not _same_object_id(current_offer_driver_id, driver_oid):
        return "offer_not_current_for_driver"
    return None


async def _mark_offer_invalid(offer: dict[str, Any], reason: str, now: datetime | None = None, session: Any = None) -> None:
    now = now or now_utc()
    update = {"$set": {"status": STALE_OFFER_STATUS, "invalid_reason": reason, "invalidated_at": now, "updated_at": now}}
    query = {"_id": offer.get("_id"), "status": "offered"}
    offers = get_collection("driver_job_offers")
    if session is not None:
        await offers.update_one(query, update, session=session)
    else:
        await offers.update_one(query, update)


async def _release_unavailable_offer(offer: dict[str, Any], reason: str, now: datetime) -> None:
    """Release a ringing offer if the driver becomes unavailable before accepting it."""
    await _mark_offer_invalid(offer, reason, now)
    booking_collection = offer.get("booking_collection") or "bookings"
    booking_id = offer.get("booking_id")
    driver_id = offer.get("driver_id")
    if not booking_id:
        return
    await get_collection(booking_collection).update_one(
        {
            "_id": booking_id,
            "status": {"$in": list(OFFERABLE_BOOKING_STATUSES)},
            "assignment.current_offer_driver_id": driver_id,
        },
        {
            "$unset": {
                "assignment.current_offer_id": "",
                "assignment.current_offer_driver_id": "",
                "assignment.current_offer_expires_at": "",
            },
            "$set": {
                "status": "awaiting_driver",
                "assignment.status": "driver_unavailable",
                "assignment.reason": reason,
                "assignment.updated_at": now,
                "updated_at": now,
            },
        },
    )
    await dispatch_paid_booking(booking_collection, booking_id)


async def dispatch_paid_booking(booking_collection: str, booking_id: str | ObjectId) -> dict[str, Any]:
    if not ObjectId.is_valid(str(booking_id)):
        return {"ok": False, "reason": "invalid_booking_id"}

    booking_oid = ObjectId(str(booking_id))
    bookings = get_collection(booking_collection)
    booking = await bookings.find_one({"_id": booking_oid})
    if not booking:
        return {"ok": False, "reason": "booking_not_found"}

    if booking.get("status") in DRIVER_SEARCH_STOPPED_STATUSES or (booking.get("assignment") or {}).get("search_stopped") is True:
        return {"ok": False, "reason": "driver_search_stopped"}

    service_type = _service_type(booking)
    if service_type not in ASSIGNABLE_SERVICE_TYPES:
        return {"ok": False, "reason": "service_not_assignable"}

    payment_status = str(booking.get("payment_status") or (booking.get("payment") or {}).get("status") or "").lower()
    if payment_status != "paid":
        return {"ok": False, "reason": "payment_not_paid"}

    if booking.get("driver_id") and str(booking.get("status") or "") in ACTIVE_JOB_STATUSES:
        return {"ok": True, "reason": "already_assigned", "driver_id": str(booking.get("driver_id"))}

    now = now_utc()
    active_offers = await get_collection("driver_job_offers").find(
        {"booking_id": booking_oid, "status": "offered", "expires_at": {"$gt": now}}
    ).sort("expires_at", 1).to_list(length=10)
    for active_offer in active_offers:
        invalid_reason = _booking_offer_invalid_reason(active_offer, booking, active_offer.get("driver_id"), now)
        if invalid_reason:
            await _mark_offer_invalid(active_offer, invalid_reason, now)
            continue
        return {"ok": True, "reason": "active_offer_exists", "driver_id": str(active_offer.get("driver_id"))}

    # Normalize pre-dispatch booking state. Do not set driver_id until accept.
    if str(booking.get("status") or "").strip().lower() not in OFFERABLE_BOOKING_STATUSES:
        await bookings.update_one(
            {"_id": booking_oid, "$or": _driver_unassigned_query()},
            {"$set": {"status": "awaiting_driver", "assignment.status": "awaiting_driver", "updated_at": now}},
        )
        booking = await bookings.find_one({"_id": booking_oid}) or booking

    state = await _next_round(service_type)
    driver = await _find_next_driver(booking, state)
    if not driver:
        await _mark_no_driver_available(bookings, booking_oid, "no_eligible_driver")
        print(
            f"[DriverAssignment] NO DRIVER AVAILABLE booking={_booking_code(booking)} service={service_type} round={state.get('round_number')} search_stopped=true",
            flush=True,
        )
        return {"ok": False, "reason": "no_driver_available"}

    driver_id = driver["_id"]
    expires_at = now_utc() + timedelta(seconds=OFFER_TTL_SECONDS)
    offer_doc = {
        "booking_id": booking_oid,
        "booking_collection": booking_collection,
        "booking_code": _booking_code(booking),
        "service_type": service_type,
        "driver_id": driver_id,
        "driver_snapshot": _driver_snapshot(driver),
        "status": "offered",
        "round_number": int(state.get("round_number") or 1),
        "search_cycle": _assignment_cycle(booking),
        "offered_at": now_utc(),
        "expires_at": expires_at,
        "created_at": now_utc(),
        "updated_at": now_utc(),
    }
    offer_result = await get_collection("driver_job_offers").insert_one(offer_doc)
    offer_doc["_id"] = offer_result.inserted_id

    update_result = await bookings.update_one(
        {"_id": booking_oid, "$or": _driver_unassigned_query()},
        {
            "$unset": {"driver_id": "", "driver_snapshot": "", "driver": "", "assigned_driver": ""},
            "$set": {
                "status": "awaiting_driver",
                "assignment.status": OFFERABLE_ASSIGNMENT_STATUS,
                "assignment.current_offer_id": offer_doc["_id"],
                "assignment.current_offer_driver_id": driver_id,
                "assignment.current_offer_expires_at": expires_at,
                "assignment.round_number": int(state.get("round_number") or 1),
                "assignment.updated_at": now_utc(),
                "updated_at": now_utc(),
            },
        },
    )
    if not update_result.modified_count:
        await _mark_offer_invalid(offer_doc, "booking_no_longer_offerable", now_utc())
        return {"ok": False, "reason": "booking_no_longer_offerable"}

    await _set_last_driver(service_type, driver_id)
    _print_offer(booking, driver, expires_at, int(state.get("round_number") or 1))
    await send_driver_job_offer_notification(driver=driver, booking=booking, offer=offer_doc)
    return {"ok": True, "reason": "offered", "driver_id": str(driver_id)}


async def restart_driver_search(booking_id: str | ObjectId, requested_by: str = "admin") -> dict[str, Any]:
    """Start a new audited assignment cycle for a paid transportation booking."""
    if not ObjectId.is_valid(str(booking_id)):
        return {"ok": False, "reason": "invalid_booking_id"}

    booking_oid = ObjectId(str(booking_id))
    bookings = get_collection("bookings")
    booking = await bookings.find_one({"_id": booking_oid})
    if not booking:
        return {"ok": False, "reason": "booking_not_found"}
    if _service_type(booking) not in ASSIGNABLE_SERVICE_TYPES:
        return {"ok": False, "reason": "service_not_assignable"}
    payment_status = str(booking.get("payment_status") or (booking.get("payment") or {}).get("status") or "").lower()
    if payment_status != "paid":
        return {"ok": False, "reason": "payment_not_paid"}
    if str(booking.get("status") or "").lower() != "no_driver_available":
        return {"ok": False, "reason": "booking_not_waiting_for_retry"}
    if is_booking_pickup_past(booking):
        return {"ok": False, "reason": "pickup_time_passed"}

    now = now_utc()
    previous_cycle = _assignment_cycle(booking)
    new_cycle = previous_cycle + 1
    reset_booking = await bookings.find_one_and_update(
        {"_id": booking_oid, "status": "no_driver_available", "assignment.search_stopped": True},
        {
            "$set": {
                "status": "awaiting_driver",
                "assignment.status": "awaiting_driver",
                "assignment.search_cycle": new_cycle,
                "assignment.last_admin_retry_at": now,
                "assignment.last_admin_retry_by": requested_by,
                "assignment.updated_at": now,
                "updated_at": now,
            },
            "$unset": {
                "assignment.reason": "",
                "assignment.search_stopped": "",
                "assignment.search_stopped_at": "",
                "assignment.excluded_driver_ids": "",
                "assignment.current_offer_id": "",
                "assignment.current_offer_driver_id": "",
                "assignment.current_offer_expires_at": "",
            },
        },
        return_document=ReturnDocument.AFTER,
    )
    if not reset_booking:
        return {"ok": False, "reason": "driver_search_already_restarted"}

    await get_collection("driver_job_offers").update_many(
        {"booking_id": booking_oid, "status": "offered"},
        {"$set": {"status": "cancelled", "cancelled_reason": "admin_search_restart", "cancelled_at": now, "updated_at": now}},
    )
    dispatch_result = await dispatch_paid_booking("bookings", booking_oid)
    return {**dispatch_result, "search_cycle": new_cycle}


async def get_current_job_offer(driver_id: str) -> dict[str, Any]:
    """Return the driver's active job offer for polling fallback."""
    if not ObjectId.is_valid(str(driver_id)):
        return {"has_offer": False, "reason": "invalid_driver_id"}

    driver_oid = ObjectId(driver_id)
    driver = await get_collection("driver_users").find_one(
        {"_id": driver_oid, "is_active": True, "is_online": True, "status": "approved", "verification_status": "approved"},
        {"_id": 1},
    )
    if not driver:
        return {"has_offer": False, "reason": "driver_not_online_or_not_approved"}

    await expire_stale_offers()

    now = now_utc()
    offers = await get_collection("driver_job_offers").find(
        {"driver_id": driver_oid, "status": "offered", "expires_at": {"$gt": now}},
    ).sort("expires_at", 1).to_list(length=10)
    if not offers:
        return {"has_offer": False, "reason": "no_active_offer", "server_time": now.isoformat()}

    last_reason = "no_active_offer"
    for offer in offers:
        booking_collection = offer.get("booking_collection") or "bookings"
        booking = await get_collection(booking_collection).find_one({"_id": offer.get("booking_id")})
        invalid_reason = _booking_offer_invalid_reason(offer, booking, driver_oid, now)
        if invalid_reason:
            last_reason = invalid_reason
            await _mark_offer_invalid(offer, invalid_reason, now)
            continue

        available, availability_reason, _ = await _driver_assignment_availability(driver_oid, now)
        if not available:
            last_reason = availability_reason
            await _release_unavailable_offer(offer, availability_reason, now)
            continue

        expires_at = offer.get("expires_at")
        seconds_remaining = 0
        if isinstance(expires_at, datetime):
            expires_at = _ensure_utc(expires_at)
            seconds_remaining = max(0, int((expires_at - now).total_seconds()))

        return {
            "has_offer": True,
            "offer": _serialize_value(offer),
            "job_preview": build_job_preview(booking or {}),
            "seconds_remaining": seconds_remaining,
            "server_time": now.isoformat(),
        }

    return {"has_offer": False, "reason": last_reason or "no_active_offer", "server_time": now.isoformat()}


async def poll_driver_job(driver_id: str) -> dict[str, Any]:
    """Mobile polling contract for the driver's currently offered job."""
    offer_state = await get_current_job_offer(driver_id)
    server_time = offer_state.get("server_time") or now_utc().isoformat()
    if not offer_state.get("has_offer"):
        return {
            "has_job": False,
            "reason": "no_active_offer",
            "poll_interval_seconds": POLL_INTERVAL_SECONDS,
            "seconds_remaining": 0,
            "server_time": server_time,
            "job": None,
        }

    offer = offer_state.get("offer") or {}
    job_preview = offer_state.get("job_preview") or {}
    booking_id = str(offer.get("booking_id") or job_preview.get("booking_id") or "")
    return {
        "has_job": True,
        "reason": "active_offer",
        "poll_interval_seconds": POLL_INTERVAL_SECONDS,
        "seconds_remaining": offer_state.get("seconds_remaining", 0),
        "server_time": server_time,
        "job": {
            "offer_id": str(offer.get("_id") or ""),
            "booking_id": booking_id,
            "booking_code": offer.get("booking_code") or job_preview.get("booking_code"),
            "service_type": offer.get("service_type") or job_preview.get("service_type"),
            "status": "offered",
            "offered_at": offer.get("offered_at"),
            "expires_at": offer.get("expires_at"),
            "preview": job_preview,
            "actions": {
                "accept_url": f"/api/driver/jobs/{booking_id}/accept" if booking_id else "",
                "reject_url": f"/api/driver/jobs/{booking_id}/status" if booking_id else "",
                "detail_url": f"/api/driver/jobs/{booking_id}" if booking_id else "",
            },
        },
    }


async def _find_one(collection, query, session: Any = None):
    if session is not None:
        return await collection.find_one(query, session=session)
    return await collection.find_one(query)


async def _find_one_and_update(collection, query, update, return_document=ReturnDocument.AFTER, session: Any = None):
    if session is not None:
        return await collection.find_one_and_update(query, update, return_document=return_document, session=session)
    return await collection.find_one_and_update(query, update, return_document=return_document)


async def _update_one(collection, query, update, session: Any = None):
    if session is not None:
        return await collection.update_one(query, update, session=session)
    return await collection.update_one(query, update)


async def _update_many(collection, query, update, session: Any = None):
    if session is not None:
        return await collection.update_many(query, update, session=session)
    return await collection.update_many(query, update)


async def _accepted_by_same_driver(booking_oid: ObjectId, driver_oid: ObjectId, session: Any = None) -> bool:
    booking = await _find_one(get_collection("bookings"), {"_id": booking_oid, "driver_id": driver_oid}, session=session)
    if not booking:
        return False
    assignment_status = str((booking.get("assignment") or {}).get("status") or "").strip().lower()
    return str(booking.get("status") or "").strip().lower() in ACTIVE_JOB_STATUSES or assignment_status == ACCEPTED_ASSIGNMENT_STATUS


async def _accept_job_core(driver_id: str, booking_id: str, session: Any = None) -> dict[str, Any]:
    now = now_utc()
    driver_oid = ObjectId(driver_id)
    booking_oid = ObjectId(booking_id)
    offers = get_collection("driver_job_offers")

    offer = await _find_one(
        offers,
        {"booking_id": booking_oid, "driver_id": driver_oid, "status": "offered", "expires_at": {"$gt": now}},
        session=session,
    )
    if not offer:
        if await _accepted_by_same_driver(booking_oid, driver_oid, session=session):
            return {"ok": True, "reason": "already_accepted"}
        return {"ok": False, "reason": "active_offer_not_found"}

    booking_collection = offer.get("booking_collection") or "bookings"
    bookings = get_collection(booking_collection)
    booking = await _find_one(bookings, {"_id": booking_oid}, session=session)
    invalid_reason = _booking_offer_invalid_reason(offer, booking, driver_oid, now)
    if invalid_reason:
        if booking and _same_object_id(booking.get("driver_id"), driver_oid):
            await _update_one(
                offers,
                {"_id": offer["_id"], "status": "offered"},
                {"$set": {"status": "accepted", "responded_at": now, "updated_at": now}},
                session=session,
            )
            return {"ok": True, "reason": "already_accepted"}
        await _mark_offer_invalid(offer, invalid_reason, now, session=session)
        return {"ok": False, "reason": invalid_reason}

    available, availability_reason, available_at = await _driver_assignment_availability(driver_oid, now)
    if not available:
        await _mark_offer_invalid(offer, availability_reason, now, session=session)
        await _update_one(
            bookings,
            {
                "_id": booking_oid,
                "status": {"$in": list(OFFERABLE_BOOKING_STATUSES)},
                "assignment.current_offer_driver_id": driver_oid,
            },
            {
                "$unset": {
                    "assignment.current_offer_id": "",
                    "assignment.current_offer_driver_id": "",
                    "assignment.current_offer_expires_at": "",
                },
                "$set": {
                    "status": "awaiting_driver",
                    "assignment.status": "driver_unavailable",
                    "assignment.reason": availability_reason,
                    "assignment.updated_at": now,
                    "updated_at": now,
                },
            },
            session=session,
        )
        return {
            "ok": False,
            "reason": availability_reason,
            "available_at": available_at.isoformat() if available_at else None,
            "redispatch_booking_id": str(booking_oid),
            "redispatch_booking_collection": booking_collection,
        }

    lock_query = {
        "_id": booking_oid,
        "status": {"$in": list(OFFERABLE_BOOKING_STATUSES)},
        "$or": _driver_unassigned_query(),
        "assignment.status": OFFERABLE_ASSIGNMENT_STATUS,
        "assignment.current_offer_driver_id": driver_oid,
    }
    current_offer_id = (booking.get("assignment") or {}).get("current_offer_id") if booking else None
    if current_offer_id:
        lock_query["assignment.current_offer_id"] = offer["_id"]

    driver_snapshot = offer.get("driver_snapshot") or {}
    accepted_booking = await _find_one_and_update(
        bookings,
        lock_query,
        {
            "$set": {
                "status": "assigned",
                "driver_id": driver_oid,
                "driver_snapshot": driver_snapshot,
                "driver": driver_snapshot,
                "assigned_driver": driver_snapshot,
                "assignment.status": ACCEPTED_ASSIGNMENT_STATUS,
                "assignment.accepted_at": now,
                "assignment.accepted_offer_id": offer["_id"],
                "assignment.updated_at": now,
                "updated_at": now,
            },
            "$unset": {
                "assignment.current_offer_id": "",
                "assignment.current_offer_driver_id": "",
                "assignment.current_offer_expires_at": "",
                "assignment.reason": "",
                "assignment.search_stopped": "",
            },
        },
        return_document=ReturnDocument.AFTER,
        session=session,
    )

    if not accepted_booking:
        latest_booking = await _find_one(bookings, {"_id": booking_oid}, session=session)
        if latest_booking and _same_object_id(latest_booking.get("driver_id"), driver_oid):
            await _update_one(
                offers,
                {"_id": offer["_id"], "status": "offered"},
                {"$set": {"status": "accepted", "responded_at": now, "updated_at": now}},
                session=session,
            )
            return {"ok": True, "reason": "already_accepted"}
        await _mark_offer_invalid(offer, "booking_no_longer_offerable", now, session=session)
        return {"ok": False, "reason": "booking_no_longer_offerable"}

    offer_update = await _update_one(
        offers,
        {"_id": offer["_id"], "status": "offered"},
        {"$set": {"status": "accepted", "responded_at": now, "updated_at": now}},
        session=session,
    )
    if not offer_update.modified_count:
        return {"ok": False, "reason": "offer_no_longer_available"}

    await _update_many(
        offers,
        {"booking_id": booking_oid, "_id": {"$ne": offer["_id"]}, "status": "offered"},
        {"$set": {"status": "cancelled", "cancelled_reason": "accepted_by_other_driver", "cancelled_at": now, "updated_at": now}},
        session=session,
    )

    print(f"[DriverAssignment] JOB ACCEPTED booking={offer.get('booking_code')} driver_id={driver_oid}", flush=True)
    return {"ok": True, "reason": "accepted"}


async def accept_job(driver_id: str, booking_id: str) -> dict[str, Any]:
    if not ObjectId.is_valid(str(driver_id)) or not ObjectId.is_valid(str(booking_id)):
        return {"ok": False, "reason": "invalid_ids"}

    # Use MongoDB transaction on Atlas/replica sets. Tests and local standalone Mongo fall back to
    # conditional atomic updates below; the same race-prevention predicates are still applied.
    try:
        db = get_database()
        async with await db.client.start_session() as session:
            async with session.start_transaction():
                result = await _accept_job_core(driver_id, booking_id, session=session)
    except Exception as exc:
        reason = str(exc).lower()
        if "transaction" not in reason and "replica" not in reason and "not initialised" not in reason and "session" not in reason:
            # Unknown transaction error; fall back only after Mongo aborted the transaction context.
            print(f"[DriverAssignment] ACCEPT transaction fallback reason={exc}", flush=True)
        result = await _accept_job_core(driver_id, booking_id, session=None)

    redispatch_booking_id = result.pop("redispatch_booking_id", None)
    redispatch_collection = result.pop("redispatch_booking_collection", "bookings")
    if redispatch_booking_id:
        await dispatch_paid_booking(redispatch_collection, redispatch_booking_id)
    return result


async def reject_job(driver_id: str, booking_id: str, note: str | None = None) -> dict[str, Any]:
    if not ObjectId.is_valid(str(driver_id)) or not ObjectId.is_valid(str(booking_id)):
        return {"ok": False, "reason": "invalid_ids"}

    now = now_utc()
    driver_oid = ObjectId(driver_id)
    booking_oid = ObjectId(booking_id)
    offer = await get_collection("driver_job_offers").find_one_and_update(
        {"booking_id": booking_oid, "driver_id": driver_oid, "status": "offered"},
        {"$set": {"status": "rejected", "rejected_at": now, "reject_note": note or "", "updated_at": now}},
        return_document=ReturnDocument.AFTER,
    )
    if not offer:
        return {"ok": False, "reason": "active_offer_not_found"}

    await get_collection("driver_users").update_one(
        {"_id": driver_oid},
        {
            "$set": {"assignment.last_rejected_at": now, "updated_at": now},
            "$unset": {"assignment.reject_skip_until_round": ""},
            "$inc": {"assignment.reject_count": 1},
        },
    )

    booking_collection = offer.get("booking_collection") or "bookings"
    await get_collection(booking_collection).update_one(
        {
            "_id": booking_oid,
            "assignment.status": OFFERABLE_ASSIGNMENT_STATUS,
            "assignment.current_offer_driver_id": driver_oid,
        },
        {
            "$addToSet": {"assignment.excluded_driver_ids": driver_oid},
            "$unset": {
                "assignment.current_offer_id": "",
                "assignment.current_offer_driver_id": "",
                "assignment.current_offer_expires_at": "",
                "driver_id": "",
                "driver_snapshot": "",
                "driver": "",
                "assigned_driver": "",
            },
            "$set": {
                "status": "awaiting_driver",
                "assignment.status": "driver_rejected",
                "assignment.last_rejected_driver_id": driver_oid,
                "assignment.updated_at": now,
                "updated_at": now,
            },
        },
    )
    print(f"[DriverAssignment] JOB REJECTED booking={offer.get('booking_code')} driver_id={driver_oid} excluded_for_booking=true", flush=True)
    return await dispatch_paid_booking(booking_collection, booking_oid)


async def expire_stale_offers() -> int:
    now = now_utc()
    offers = await get_collection("driver_job_offers").find({"status": "offered", "expires_at": {"$lte": now}}).to_list(length=100)
    expired_count = 0
    for offer in offers:
        result = await get_collection("driver_job_offers").update_one(
            {"_id": offer["_id"], "status": "offered"},
            {"$set": {"status": "timeout", "timed_out_at": now, "updated_at": now}},
        )
        if not result.modified_count:
            continue
        expired_count += 1
        booking_collection = offer.get("booking_collection") or "bookings"
        booking_oid = offer.get("booking_id")
        driver_oid = offer.get("driver_id")
        await get_collection(booking_collection).update_one(
            {
                "_id": booking_oid,
                "assignment.status": OFFERABLE_ASSIGNMENT_STATUS,
                "assignment.current_offer_driver_id": driver_oid,
            },
            {
                "$addToSet": {"assignment.excluded_driver_ids": driver_oid},
                "$unset": {
                    "assignment.current_offer_id": "",
                    "assignment.current_offer_driver_id": "",
                    "assignment.current_offer_expires_at": "",
                    "driver_id": "",
                    "driver_snapshot": "",
                    "driver": "",
                    "assigned_driver": "",
                },
                "$set": {
                    "status": "awaiting_driver",
                    "assignment.status": "offer_timeout",
                    "assignment.last_timeout_driver_id": driver_oid,
                    "assignment.updated_at": now,
                    "updated_at": now,
                },
            },
        )
        print(f"[DriverAssignment] JOB OFFER TIMEOUT booking={offer.get('booking_code')} driver_id={driver_oid} excluded_for_booking=true", flush=True)
        await dispatch_paid_booking(booking_collection, booking_oid)
    return expired_count


async def dispatch_waiting_paid_bookings(limit: int = 20) -> dict[str, Any]:
    bookings = await get_collection("bookings").find(
        {
            "service_type": {"$in": list(ASSIGNABLE_SERVICE_TYPES)},
            "payment_status": "paid",
            "status": {"$in": list(OFFERABLE_BOOKING_STATUSES)},
            "assignment.search_stopped": {"$ne": True},
            "assignment.status": {"$nin": ["no_eligible_driver", "no_driver_available"]},
            "$or": _driver_unassigned_query(),
        }
    ).sort("created_at", 1).to_list(length=limit)
    results = []
    for booking in bookings:
        result = await dispatch_paid_booking("bookings", booking["_id"])
        results.append({"booking_id": str(booking["_id"]), "booking_code": _booking_code(booking), **result})
    return {"checked": len(bookings), "results": results}


async def _timeout_worker() -> None:
    while True:
        with contextlib.suppress(Exception):
            await expire_stale_offers()
        await asyncio.sleep(15)


def start_assignment_timeout_worker() -> None:
    global _timeout_worker_task
    if _timeout_worker_task and not _timeout_worker_task.done():
        return
    _timeout_worker_task = asyncio.create_task(_timeout_worker())


async def stop_assignment_timeout_worker() -> None:
    global _timeout_worker_task
    if not _timeout_worker_task:
        return
    _timeout_worker_task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await _timeout_worker_task
    _timeout_worker_task = None
