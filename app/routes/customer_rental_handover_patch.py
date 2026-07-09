from __future__ import annotations

import html
from urllib.parse import unquote

import fastapi
from bson import ObjectId

from app.core.database import get_collection
from app.routes import customer_bookings_dashboard_patch as dashboard
from app.services import payment_service
from app.services.handover_otp_service import generate_ride_otp, now_utc
from app.services.rental_availability_service import activate_booking_locks

_ORIGINAL_FASTAPI_INIT = fastapi.FastAPI.__init__
_ORIGINAL_RIDE_OTP_BLOCK = dashboard._ride_otp_block
_ORIGINAL_LOAD_BOOKING_BY_CODE = dashboard._load_customer_booking_by_code
_ORIGINAL_LOAD_BOOKINGS = dashboard._load_customer_bookings
_ORIGINAL_UPDATE_BOOKING_AFTER_PAYMENT = payment_service.update_booking_after_payment


def _e(value) -> str:
    return html.escape(str(value or ""))


def _booking_service_type(booking: dict) -> str:
    return str(booking.get("service_type") or booking.get("module") or "").strip()


def _payment_is_paid(booking: dict, payment_status: str | None = None) -> bool:
    status = str(payment_status or booking.get("payment_status") or (booking.get("payment") or {}).get("status") or "").strip().lower()
    return status in {"paid", "settlement", "capture"}


def _is_rental_booking(booking: dict | None) -> bool:
    if not booking:
        return False
    if _booking_service_type(booking) == "rental":
        return True
    if booking.get("source") == "public_rental":
        return True
    if booking.get("rental_details"):
        return True
    availability = booking.get("availability") or {}
    return bool(availability.get("unit_slug"))


def _group_code(code: str) -> str:
    clean = "".join(ch for ch in str(code or "") if ch.isdigit()) or str(code or "").strip()
    return " ".join(clean[index:index + 3] for index in range(0, len(clean), 3))


def _rental_handover_otp_block(booking: dict, payment_status: str) -> str:
    if not _is_rental_booking(booking) or not _payment_is_paid(booking, payment_status):
        return ""

    fulfillment = booking.get("fulfillment") or {}
    otp_doc = fulfillment.get("handover_otp") or {}
    fulfillment_status = str(fulfillment.get("status") or "").strip().lower()
    otp_status = str(otp_doc.get("status") or "").strip().lower()

    if fulfillment_status == "handover_verified" or otp_status == "verified":
        return """
      <div class="ride-otp-box">
        <div><span>Handover</span><strong>Verified</strong></div>
        <p>This rental unit handover has been verified by Bro Dewata.</p>
      </div>
    """

    code = str(otp_doc.get("display_code") or "").strip()
    if not code:
        return ""

    return f"""
      <div class="ride-otp-box">
        <div><span>Handover OTP</span><strong>{_e(_group_code(code))}</strong></div>
        <p>Show this code to Bro Dewata staff during vehicle handover.</p>
      </div>
    """


def _patched_ride_otp_block(booking: dict, payment_status: str) -> str:
    rental_block = _rental_handover_otp_block(booking, payment_status)
    if rental_block:
        return rental_block
    return _ORIGINAL_RIDE_OTP_BLOCK(booking, payment_status)


async def _ensure_rental_customer_handover_code(booking: dict | None) -> dict | None:
    if not booking or not _is_rental_booking(booking) or not _payment_is_paid(booking):
        return booking

    fulfillment = booking.get("fulfillment") or {}
    otp_doc = fulfillment.get("handover_otp") or {}
    if str(fulfillment.get("status") or "").lower() == "handover_verified":
        return booking
    if str(otp_doc.get("display_code") or "").strip() and str(otp_doc.get("status") or "active") == "active":
        return booking

    booking_id = booking.get("_id")
    if not ObjectId.is_valid(str(booking_id)):
        return booking

    now = now_utc()
    _, new_fulfillment = generate_ride_otp(fulfillment, expose_code=True)
    history = [
        *(booking.get("status_history") or []),
        {
            "status": "awaiting_handover",
            "at": now,
            "by": "system",
            "note": "Customer handover OTP generated after rental payment",
        },
    ]

    await get_collection("bookings").update_one(
        {"_id": ObjectId(str(booking_id))},
        {
            "$set": {
                "fulfillment": new_fulfillment,
                "status": "awaiting_handover",
                "status_history": history,
                "updated_at": now,
            }
        },
    )
    refreshed = await get_collection("bookings").find_one({"_id": ObjectId(str(booking_id))})
    return refreshed or booking


async def _patched_load_customer_booking_by_code(customer_user: dict, booking_code: str) -> dict | None:
    booking = await _ORIGINAL_LOAD_BOOKING_BY_CODE(customer_user, booking_code)
    return await _ensure_rental_customer_handover_code(booking)


async def _patched_load_customer_bookings(customer_user: dict) -> list[dict]:
    bookings = await _ORIGINAL_LOAD_BOOKINGS(customer_user)
    patched: list[dict] = []
    for booking in bookings:
        patched.append(await _ensure_rental_customer_handover_code(booking) or booking)
    return patched


async def _patched_update_booking_after_payment(payment: dict, status: str, paid_at):
    await _ORIGINAL_UPDATE_BOOKING_AFTER_PAYMENT(payment, status, paid_at)
    if str(status or "").lower() != "paid":
        return

    source = payment.get("source") or {}
    booking_id = source.get("id")
    collection_name = str(source.get("collection") or "bookings")
    if collection_name != "bookings" or not ObjectId.is_valid(str(booking_id)):
        return
    booking = await get_collection("bookings").find_one({"_id": ObjectId(str(booking_id))})
    await _ensure_rental_customer_handover_code(booking)


def _booking_identifier_from_admin_handover_path(path: str) -> str:
    # /admin/rental/bookings/{booking_id}/handover/verify
    parts = [part for part in path.strip("/").split("/") if part]
    try:
        idx = parts.index("bookings")
        return unquote(parts[idx + 1])
    except Exception:
        return ""


async def _booking_oid_from_identifier(identifier: str) -> ObjectId | None:
    identifier = str(identifier or "").strip()
    if not identifier:
        return None
    if ObjectId.is_valid(identifier):
        return ObjectId(identifier)
    doc = await get_collection("bookings").find_one({"booking_code": identifier}, {"_id": 1})
    return doc.get("_id") if doc else None


def _install_rental_handover_patch(app: fastapi.FastAPI) -> None:
    if getattr(app.state, "brod_customer_rental_handover_patch_registered", False):
        return

    @app.middleware("http")
    async def rental_handover_lock_middleware(request: fastapi.Request, call_next):
        path = request.url.path.rstrip("/")
        should_sync = (
            request.method.upper() == "POST"
            and path.startswith("/admin/rental/bookings/")
            and path.endswith("/handover/verify")
        )
        response = await call_next(request)
        if should_sync and response.status_code < 400:
            try:
                identifier = _booking_identifier_from_admin_handover_path(path)
                booking_oid = await _booking_oid_from_identifier(identifier)
                if booking_oid:
                    await activate_booking_locks(booking_oid)
            except Exception:
                pass
        return response

    app.state.brod_customer_rental_handover_patch_registered = True


def _custom_fastapi_init(self, *args, **kwargs):
    _ORIGINAL_FASTAPI_INIT(self, *args, **kwargs)
    _install_rental_handover_patch(self)


# Patch the dashboard render/load helpers used by the existing customer bookings middleware.
dashboard._ride_otp_block = _patched_ride_otp_block
dashboard._load_customer_booking_by_code = _patched_load_customer_booking_by_code
dashboard._load_customer_bookings = _patched_load_customer_bookings

# Patch future paid payment webhook processing for rental handover codes.
payment_service.update_booking_after_payment = _patched_update_booking_after_payment

# Patch future FastAPI app initialization to install admin handover lock sync middleware.
fastapi.FastAPI.__init__ = _custom_fastapi_init
