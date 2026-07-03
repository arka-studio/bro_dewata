from __future__ import annotations

import asyncio
import contextlib
from datetime import datetime, timedelta, timezone
from typing import Any

from bson import ObjectId
from pymongo import ReturnDocument

from app.core.database import get_collection
from app.services.driver_notification_service import send_driver_job_offer_notification


OFFER_TTL_SECONDS = 120
POLL_INTERVAL_SECONDS = 5
REJECT_SKIP_ROUNDS = 2
ACTIVE_JOB_STATUSES = {"assigned", "accepted", "on_the_way", "arrived", "trip_started"}
ASSIGNABLE_SERVICE_TYPES = {"airport_transfer", "private_drop_off"}
DRIVER_SEARCH_STOPPED_STATUSES = {"no_driver_available"}

_timeout_worker_task: asyncio.Task | None = None


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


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
            "status": booking.get("status"),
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
    parts = [
        vehicle.get("brand"),
        vehicle.get("model"),
        vehicle.get("color"),
        vehicle.get("plate_number"),
    ]
    return " ".join(str(part).strip() for part in parts if str(part or "").strip()) or "-"


def _driver_supports_service(driver: dict[str, Any], service_type: str) -> bool:
    if service_type not in ASSIGNABLE_SERVICE_TYPES:
        return False
    services = ((driver.get("vehicle") or {}).get("services") or {})
    return services.get(service_type) is True


def _driver_query(service_type: str, round_number: int) -> dict[str, Any]:
    return {
        "is_active": True,
        "is_online": True,
        "status": "approved",
        "verification_status": "approved",
        f"vehicle.services.{service_type}": True,
        "$or": [
            {"assignment.reject_skip_until_round": {"$exists": False}},
            {"assignment.reject_skip_until_round": None},
            {"assignment.reject_skip_until_round": {"$lt": round_number}},
        ],
    }


async def initialize_assignment_indexes() -> None:
    offers = get_collection("driver_job_offers")
    await offers.create_index("booking_id")
    await offers.create_index("driver_id")
    await offers.create_index("status")
    await offers.create_index("expires_at")
    await offers.create_index([("booking_id", 1), ("status", 1)])
    await offers.create_index([("driver_id", 1), ("status", 1), ("expires_at", 1)])

    states = get_collection("driver_assignment_state")
    await states.create_index("service_type", unique=True)

    drivers = get_collection("driver_users")
    await drivers.create_index("assignment.reject_skip_until_round")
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


async def _driver_has_active_job(driver_id: ObjectId) -> bool:
    return bool(
        await get_collection("bookings").find_one(
            {"driver_id": driver_id, "status": {"$in": list(ACTIVE_JOB_STATUSES)}},
            {"_id": 1},
        )
    )


async def _driver_already_offered(booking_id: ObjectId, driver_id: ObjectId) -> bool:
    return bool(
        await get_collection("driver_job_offers").find_one(
            {"booking_id": booking_id, "driver_id": driver_id},
            {"_id": 1},
        )
    )


def _excluded_driver_ids(booking: dict[str, Any]) -> set[str]:
    assignment = booking.get("assignment") or {}
    excluded = assignment.get("excluded_driver_ids") or []
    return {str(driver_id) for driver_id in excluded if driver_id}


async def _find_next_driver(booking: dict[str, Any], state: dict[str, Any]) -> dict[str, Any] | None:
    service_type = _service_type(booking)
    round_number = int(state.get("round_number") or 1)
    last_driver_id = state.get("last_driver_id")
    booking_id = booking["_id"]
    # Keep permanent same-booking blacklist disabled: rejected drivers are only
    # skipped by assignment.reject_skip_until_round for REJECT_SKIP_ROUNDS rounds.
    # excluded_driver_ids = _excluded_driver_ids(booking)

    drivers = await get_collection("driver_users").find(_driver_query(service_type, round_number)).sort("created_at", 1).to_list(length=500)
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
        # Permanent same-booking blacklist disabled; see note above.
        # if str(driver_id) in excluded_driver_ids:
        #     continue
        if not _driver_supports_service(driver, service_type):
            continue
        if await _driver_has_active_job(driver_id):
            continue
        # Permanent same-booking offer history skip disabled so reject only
        # blocks the driver for REJECT_SKIP_ROUNDS rounds.
        # if await _driver_already_offered(booking_id, driver_id):
        #     continue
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
    return {
        "name": driver.get("name"),
        "phone": driver.get("phone"),
        "vehicle": driver.get("vehicle") or {},
    }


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

    existing_offer = await get_collection("driver_job_offers").find_one(
        {"booking_id": booking_oid, "status": "offered", "expires_at": {"$gt": now_utc()}},
        {"_id": 1, "driver_id": 1},
    )
    if existing_offer:
        return {"ok": True, "reason": "active_offer_exists", "driver_id": str(existing_offer.get("driver_id"))}

    if booking.get("driver_id") and str(booking.get("status") or "") in ACTIVE_JOB_STATUSES:
        return {"ok": True, "reason": "already_assigned", "driver_id": str(booking.get("driver_id"))}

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
        "offered_at": now_utc(),
        "expires_at": expires_at,
        "created_at": now_utc(),
        "updated_at": now_utc(),
    }
    offer_result = await get_collection("driver_job_offers").insert_one(offer_doc)
    offer_doc["_id"] = offer_result.inserted_id

    await bookings.update_one(
        {"_id": booking_oid},
        {
            "$set": {
                "status": "assigned",
                "driver_id": driver_id,
                "driver_snapshot": _driver_snapshot(driver),
                "assignment.status": "offered",
                "assignment.current_offer_driver_id": driver_id,
                "assignment.current_offer_expires_at": expires_at,
                "assignment.round_number": int(state.get("round_number") or 1),
                "assignment.updated_at": now_utc(),
                "updated_at": now_utc(),
            }
        },
    )
    await _set_last_driver(service_type, driver_id)
    _print_offer(booking, driver, expires_at, int(state.get("round_number") or 1))
    await send_driver_job_offer_notification(driver=driver, booking=booking, offer=offer_doc)
    return {"ok": True, "reason": "offered", "driver_id": str(driver_id)}


async def get_current_job_offer(driver_id: str) -> dict[str, Any]:
    """Return the driver's active job offer for polling fallback."""
    if not ObjectId.is_valid(str(driver_id)):
        return {"has_offer": False, "reason": "invalid_driver_id"}

    driver_oid = ObjectId(driver_id)
    driver = await get_collection("driver_users").find_one(
        {
            "_id": driver_oid,
            "is_active": True,
            "is_online": True,
            "status": "approved",
            "verification_status": "approved",
        },
        {"_id": 1},
    )
    if not driver:
        return {"has_offer": False, "reason": "driver_not_online_or_not_approved"}

    await expire_stale_offers()

    now = now_utc()
    offer = await get_collection("driver_job_offers").find_one(
        {"driver_id": driver_oid, "status": "offered", "expires_at": {"$gt": now}},
        sort=[("expires_at", 1)],
    )
    if not offer:
        return {"has_offer": False, "reason": "no_active_offer"}

    booking_collection = offer.get("booking_collection") or "bookings"
    booking = await get_collection(booking_collection).find_one(
        {"_id": offer.get("booking_id"), "driver_id": driver_oid}
    )
    if not booking:
        return {"has_offer": False, "reason": "booking_not_found"}

    expires_at = offer.get("expires_at")
    seconds_remaining = 0
    if isinstance(expires_at, datetime):
        expires_at = _ensure_utc(expires_at)
        seconds_remaining = max(0, int((expires_at - now).total_seconds()))

    return {
        "has_offer": True,
        "offer": _serialize_value(offer),
        "job_preview": build_job_preview(booking),
        "seconds_remaining": seconds_remaining,
        "server_time": now.isoformat(),
    }


async def poll_driver_job(driver_id: str) -> dict[str, Any]:
    """Mobile polling contract for the driver's currently offered job."""
    offer_state = await get_current_job_offer(driver_id)
    server_time = offer_state.get("server_time") or now_utc().isoformat()

    if not offer_state.get("has_offer"):
        return {
            "has_job": False,
            "reason": offer_state.get("reason") or "no_active_offer",
            "poll_interval_seconds": POLL_INTERVAL_SECONDS,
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


async def dispatch_waiting_paid_bookings(limit: int = 20) -> dict[str, Any]:
    """Retry paid transport bookings that are waiting for an online driver."""
    bookings = await get_collection("bookings").find(
        {
            "service_type": {"$in": list(ASSIGNABLE_SERVICE_TYPES)},
            "payment_status": "paid",
            "status": "awaiting_driver",
            "assignment.search_stopped": {"$ne": True},
            "assignment.status": {"$nin": ["no_eligible_driver", "no_driver_available"]},
            "$or": [
                {"driver_id": {"$exists": False}},
                {"driver_id": None},
                {"driver_id": ""},
            ],
        }
    ).sort("created_at", 1).to_list(length=limit)

    results = []
    for booking in bookings:
        result = await dispatch_paid_booking("bookings", booking["_id"])
        results.append(
            {
                "booking_id": str(booking["_id"]),
                "booking_code": _booking_code(booking),
                **result,
            }
        )
    return {"checked": len(bookings), "results": results}


async def accept_job(driver_id: str, booking_id: str) -> dict[str, Any]:
    if not ObjectId.is_valid(str(driver_id)) or not ObjectId.is_valid(str(booking_id)):
        return {"ok": False, "reason": "invalid_ids"}

    now = now_utc()
    driver_oid = ObjectId(driver_id)
    booking_oid = ObjectId(booking_id)
    offer = await get_collection("driver_job_offers").find_one_and_update(
        {"booking_id": booking_oid, "driver_id": driver_oid, "status": "offered", "expires_at": {"$gt": now}},
        {"$set": {"status": "accepted", "responded_at": now, "updated_at": now}},
        return_document=ReturnDocument.AFTER,
    )
    if not offer:
        return {"ok": False, "reason": "active_offer_not_found"}

    await get_collection(offer.get("booking_collection") or "bookings").update_one(
        {"_id": booking_oid, "driver_id": driver_oid},
        {
            "$set": {
                "status": "accepted",
                "assignment.status": "accepted",
                "assignment.accepted_at": now,
                "updated_at": now,
            }
        },
    )
    print(f"[DriverAssignment] JOB ACCEPTED booking={offer.get('booking_code')} driver_id={driver_oid}", flush=True)
    return {"ok": True, "reason": "accepted"}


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

    service_type = str(offer.get("service_type") or "")
    state = await get_collection("driver_assignment_state").find_one({"service_type": service_type}) or {}
    current_round = int(state.get("round_number") or offer.get("round_number") or 1)
    await get_collection("driver_users").update_one(
        {"_id": driver_oid},
        {
            "$set": {
                "assignment.reject_skip_until_round": current_round + REJECT_SKIP_ROUNDS,
                "assignment.last_rejected_at": now,
                "updated_at": now,
            },
            "$inc": {"assignment.reject_count": 1},
        },
    )

    booking_collection = offer.get("booking_collection") or "bookings"
    await get_collection(booking_collection).update_one(
        {"_id": booking_oid, "driver_id": driver_oid},
        {
            # No permanent blacklist: reject is handled by reject_skip_until_round
            # so the driver is skipped for REJECT_SKIP_ROUNDS rounds only.
            # "$addToSet": {"assignment.excluded_driver_ids": driver_oid},
            "$unset": {"driver_id": "", "driver_snapshot": ""},
            "$set": {
                "status": "awaiting_driver",
                "assignment.status": "driver_rejected",
                "assignment.last_rejected_driver_id": driver_oid,
                "assignment.updated_at": now,
                "updated_at": now,
            },
        },
    )
    print(
        f"[DriverAssignment] JOB REJECTED booking={offer.get('booking_code')} driver_id={driver_oid} skip_until_round={current_round + REJECT_SKIP_ROUNDS}",
        flush=True,
    )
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
            {"_id": booking_oid, "driver_id": driver_oid},
            {
                # No permanent blacklist: timeout only releases this offer.
                # "$addToSet": {"assignment.excluded_driver_ids": driver_oid},
                "$unset": {"driver_id": "", "driver_snapshot": ""},
                "$set": {
                    "status": "awaiting_driver",
                    "assignment.status": "offer_timeout",
                    "assignment.last_timeout_driver_id": driver_oid,
                    "assignment.updated_at": now,
                    "updated_at": now,
                },
            },
        )
        print(f"[DriverAssignment] JOB OFFER TIMEOUT booking={offer.get('booking_code')} driver_id={driver_oid}", flush=True)
        await dispatch_paid_booking(booking_collection, booking_oid)
    return expired_count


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
