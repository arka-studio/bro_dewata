from datetime import datetime, timezone
import re
from typing import Any
from urllib.parse import urlencode

from bson import ObjectId
from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app.core.auth import require_admin
from app.core.database import get_collection

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")

BOOKING_TYPES = ["product", "package", "custom", "transportation"]
BOOKING_STATUSES = [
    "new", "contacted", "waiting_payment", "pending_payment", "await_driver", "awaiting_driver",
    "confirmed", "assigned", "accepted", "on_the_way", "arrived", "trip_started", "on_trip",
    "no_driver_available", "completed", "cancelled",
]
TRANSPORT_SERVICE_TYPES = {"airport_transfer", "private_drop_off"}
ADMIN_TERMINAL_SOURCE_STATUSES = {
    "assigned", "accepted", "confirmed", "on_the_way", "arrived", "trip_started", "on_trip",
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _clean(value: Any) -> str | None:
    if value is None:
        return None
    value = str(value).strip()
    return value or None


def _to_int(value: Any, default: int = 0) -> int:
    try:
        if value in (None, ""):
            return default
        return int(float(value))
    except (TypeError, ValueError):
        return default


def _money_text(value: Any, currency: str = "IDR") -> str:
    try:
        amount = float(value or 0)
    except (TypeError, ValueError):
        amount = 0
    if currency.upper() == "IDR":
        return f"IDR {amount:,.0f}"
    return f"{currency.upper()} {amount:,.2f}"


def _normalise_type(value: Any) -> str:
    value = str(value or "custom").strip().lower()
    return value if value in BOOKING_TYPES else "custom"


def _normalise_status(value: Any) -> str:
    value = str(value or "new").strip().lower()
    return value if value in BOOKING_STATUSES else "new"


def _doc_id_query(value: str) -> dict:
    value = str(value).strip()
    if ObjectId.is_valid(value):
        return {"_id": ObjectId(value)}
    return {"booking_code": value}


def _serialize(value: Any) -> Any:
    if isinstance(value, ObjectId):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, list):
        return [_serialize(item) for item in value]
    if isinstance(value, dict):
        return {key: _serialize(item) for key, item in value.items()}
    return value


def _status_badge(status: str) -> str:
    return {
        "new": "primary",
        "contacted": "info",
        "waiting_payment": "warning",
        "confirmed": "success",
        "assigned": "primary",
        "accepted": "primary",
        "on_the_way": "info",
        "arrived": "info",
        "trip_started": "warning",
        "on_trip": "warning",
        "no_driver_available": "danger",
        "completed": "secondary",
        "cancelled": "danger",
    }.get(status, "secondary")


def _prepare_booking(doc: dict) -> dict:
    from app.services.driver_assignment_service import is_booking_pickup_past

    item = _serialize(doc)
    customer = item.get("customer") or {}
    request_details = item.get("request_details") or {}
    route = item.get("route") or {}
    pickup = route.get("pickup") or item.get("pickup") or {}
    destination = route.get("destination") or item.get("destination") or {}
    selected_vehicle = item.get("selected_vehicle") or {}
    pricing = item.get("pricing") or item.get("price") or {}
    payment = item.get("payment") or {}
    service_type = str(item.get("service_type") or "").strip()

    item["status"] = _normalise_status(item.get("status"))
    item["booking_type"] = "transportation" if service_type in TRANSPORT_SERVICE_TYPES else _normalise_type(item.get("booking_type"))
    item["status_badge"] = _status_badge(item["status"])
    item["customer_name"] = item.get("customer_name") or item.get("name") or customer.get("full_name") or customer.get("name") or "Guest"
    item["customer_whatsapp"] = item.get("customer_whatsapp") or item.get("whatsapp") or item.get("phone") or customer.get("whatsapp") or customer.get("phone")
    item["customer_email"] = item.get("customer_email") or item.get("email") or customer.get("email")
    item["product_name"] = item.get("product_name") or item.get("package_name") or item.get("item_name") or selected_vehicle.get("label") or selected_vehicle.get("name") or "Custom inquiry"
    item["vendor_name"] = item.get("vendor_name") or item.get("vendor_slug") or "-"
    adults = _to_int(request_details.get("adults"), 0)
    children = _to_int(request_details.get("children"), 0)
    item["guest_count"] = _to_int(item.get("guest_count") or item.get("guests"), adults + children)
    item["travel_date"] = item.get("travel_date") or request_details.get("date")
    item["pickup_location"] = item.get("pickup_location") or pickup.get("name") or request_details.get("pickup_name")
    item["dropoff_location"] = item.get("dropoff_location") or destination.get("name") or request_details.get("destination_name")
    item["is_transport_booking"] = item.get("service_type") in TRANSPORT_SERVICE_TYPES
    item["can_admin_complete"] = item["is_transport_booking"] and item["status"] in ADMIN_TERMINAL_SOURCE_STATUSES
    item["can_admin_cancel"] = item["is_transport_booking"] and item["status"] not in {"completed", "cancelled"}
    item["can_search_driver_again"] = (
        item["is_transport_booking"]
        and item["status"] == "no_driver_available"
        and str(item.get("payment_status") or (item.get("payment") or {}).get("status") or "").lower() == "paid"
        and not is_booking_pickup_past(doc)
    )
    item["transport"] = {
        "service_label": {"airport_transfer": "Airport Transfer", "private_drop_off": "Private Drop Off"}.get(service_type, service_type.replace("_", " ").title()),
        "transfer_type": request_details.get("transfer_type") or route.get("transfer_type") or "-",
        "date": request_details.get("date") or "-",
        "time": request_details.get("time") or "-",
        "pickup": pickup.get("name") or request_details.get("pickup_name") or "-",
        "destination": destination.get("name") or request_details.get("destination_name") or "-",
        "distance": route.get("distance_text") or "-",
        "duration": route.get("duration_text") or "-",
        "adults": adults,
        "children": children,
        "luggage": _to_int(request_details.get("luggage"), 0),
        "vehicle_label": selected_vehicle.get("label") or selected_vehicle.get("name") or "-",
        "vehicle_description": selected_vehicle.get("description") or "-",
        "vehicle_capacity": selected_vehicle.get("max_pax"),
        "vehicle_luggage": selected_vehicle.get("max_luggage"),
        "currency": pricing.get("currency") or "IDR",
        "total": pricing.get("total_estimate") or pricing.get("total") or pricing.get("final_amount") or payment.get("gross_amount") or 0,
        "payment_status": item.get("payment_status") or payment.get("status") or "-",
        "payment_method": payment.get("selected_payment_method") or payment.get("method") or "-",
        "payment_code": payment.get("payment_code") or "-",
        "paid_at": payment.get("paid_at"),
        "flight": item.get("flight") or {},
        "operational": item.get("operational_details") or {},
        "assistance": item.get("assistance") or {},
        "assignment": item.get("assignment") or {},
        "driver": item.get("driver_snapshot") or item.get("assigned_driver") or item.get("driver") or {},
    }
    item["transport"]["total_text"] = _money_text(item["transport"]["total"], item["transport"]["currency"])
    return item


async def _load_vendors() -> list[dict]:
    docs = await get_collection("vendors").find({}).sort("name", 1).to_list(length=500)
    return [{"_id": str(doc.get("_id")), "slug": doc.get("slug"), "name": doc.get("name") or doc.get("slug")} for doc in docs]


async def _load_products() -> list[dict]:
    docs = await get_collection("products").find({}).sort("name", 1).to_list(length=500)
    return [{"_id": str(doc.get("_id")), "slug": doc.get("slug"), "name": doc.get("name") or doc.get("slug"), "vendor_slug": doc.get("vendor_slug")} for doc in docs]


def _booking_context(request: Request, admin: dict | None = None, **extra) -> dict:
    return {
        "request": request,
        "admin": admin or getattr(request.state, "admin", {"name": "Admin"}),
        "booking_types": BOOKING_TYPES,
        "booking_statuses": BOOKING_STATUSES,
        **extra,
    }


async def _build_booking_doc(data: dict, existing: dict | None = None) -> dict:
    product_slug = _clean(data.get("product_slug"))
    vendor_slug = _clean(data.get("vendor_slug"))
    product = None
    vendor = None

    if product_slug:
        product = await get_collection("products").find_one({"slug": product_slug})
        if product:
            vendor_slug = vendor_slug or product.get("vendor_slug")

    if vendor_slug:
        vendor = await get_collection("vendors").find_one({"slug": vendor_slug})

    booking_type = _normalise_type(data.get("booking_type") or ("product" if product_slug else "custom"))
    status = _normalise_status(data.get("status") or (existing or {}).get("status") or "new")

    doc = {
        "booking_type": booking_type,
        "status": status,
        "customer_name": _clean(data.get("customer_name") or data.get("name")) or "Guest",
        "customer_email": _clean(data.get("customer_email") or data.get("email")),
        "customer_whatsapp": _clean(data.get("customer_whatsapp") or data.get("whatsapp") or data.get("phone")),
        "product_slug": product_slug,
        "product_name": _clean(data.get("product_name")) or (product or {}).get("name"),
        "package_slug": _clean(data.get("package_slug")),
        "package_name": _clean(data.get("package_name")),
        "vendor_slug": vendor_slug,
        "vendor_name": _clean(data.get("vendor_name")) or (vendor or {}).get("name"),
        "travel_date": _clean(data.get("travel_date")),
        "pickup_location": _clean(data.get("pickup_location")),
        "dropoff_location": _clean(data.get("dropoff_location")),
        "guest_count": _to_int(data.get("guest_count") or data.get("guests"), 1),
        "notes": _clean(data.get("notes")),
        "admin_notes": _clean(data.get("admin_notes")) or (existing or {}).get("admin_notes"),
        "source": _clean(data.get("source")) or (existing or {}).get("source") or "admin",
        "updated_at": _now(),
    }
    if not existing:
        doc["created_at"] = _now()
        doc["status_history"] = [{"status": status, "at": _now(), "by": "system", "note": "Booking created"}]
    return doc


async def _insert_booking(doc: dict) -> dict:
    collection = get_collection("bookings")
    result = await collection.insert_one(doc)
    booking_code = f"BD-{doc['created_at'].strftime('%Y%m%d')}-{str(result.inserted_id)[-6:].upper()}"
    await collection.update_one({"_id": result.inserted_id}, {"$set": {"booking_code": booking_code}})
    created = await collection.find_one({"_id": result.inserted_id})
    return created


@router.get("/admin/bookings", response_class=HTMLResponse)
async def bookings_list(
    request: Request,
    q: str = Query(""),
    status: str = Query("all"),
    booking_type: str = Query("all"),
    admin: dict = Depends(require_admin),
):
    query: dict[str, Any] = {}
    ands = []
    if status != "all":
        query["status"] = _normalise_status(status)
    if booking_type != "all":
        query["booking_type"] = _normalise_type(booking_type)
    if q.strip():
        rx = {"$regex": re.escape(q.strip()), "$options": "i"}
        ands.append({"$or": [
            {"booking_code": rx}, {"customer_name": rx}, {"customer_email": rx},
            {"customer_whatsapp": rx}, {"product_name": rx}, {"vendor_name": rx},
            {"product_slug": rx}, {"vendor_slug": rx},
        ]})
    if ands:
        query["$and"] = ands

    collection = get_collection("bookings")
    docs = await collection.find(query).sort("created_at", -1).to_list(length=500)
    bookings = [_prepare_booking(doc) for doc in docs]
    stats = {
        "total": await collection.count_documents({}),
        "new": await collection.count_documents({"status": "new"}),
        "waiting_payment": await collection.count_documents({"status": "waiting_payment"}),
        "confirmed": await collection.count_documents({"status": "confirmed"}),
    }
    return templates.TemplateResponse(
        "admin/bookings/list.html",
        _booking_context(
            request,
            admin,
            title="Bookings & Inquiries — Bro Dewata Admin",
            bookings=bookings,
            stats=stats,
            current_q=q,
            current_status=status,
            current_type=booking_type,
        ),
    )


@router.get("/admin/bookings/create", response_class=HTMLResponse)
async def booking_create_page(request: Request, admin: dict = Depends(require_admin)):
    return templates.TemplateResponse(
        "admin/bookings/form.html",
        _booking_context(
            request,
            admin,
            title="Create Booking / Inquiry",
            mode="create",
            booking={},
            products=await _load_products(),
            vendors=await _load_vendors(),
            error=None,
        ),
    )


@router.post("/admin/bookings/create", response_class=HTMLResponse)
async def booking_create(
    request: Request,
    booking_type: str = Form("custom"),
    status: str = Form("new"),
    customer_name: str = Form(...),
    customer_email: str = Form(None),
    customer_whatsapp: str = Form(None),
    product_slug: str = Form(None),
    package_slug: str = Form(None),
    vendor_slug: str = Form(None),
    travel_date: str = Form(None),
    pickup_location: str = Form(None),
    dropoff_location: str = Form(None),
    guest_count: str = Form("1"),
    notes: str = Form(None),
    admin_notes: str = Form(None),
    admin: dict = Depends(require_admin),
):
    data = dict(locals())
    doc = await _build_booking_doc(data)
    created = await _insert_booking(doc)
    return RedirectResponse(url=f"/admin/bookings/{created['booking_code']}?created=1", status_code=303)


@router.get("/admin/bookings/{booking_id}", response_class=HTMLResponse)
async def booking_detail(request: Request, booking_id: str, admin: dict = Depends(require_admin)):
    doc = await get_collection("bookings").find_one(_doc_id_query(booking_id))
    if not doc:
        raise HTTPException(status_code=404, detail="Booking not found")
    booking = _prepare_booking(doc)
    return templates.TemplateResponse(
        "admin/bookings/detail.html",
        _booking_context(request, admin, title=f"{booking.get('booking_code', 'Booking')} — Bro Dewata Admin", booking=booking),
    )


@router.get("/admin/bookings/{booking_id}/edit", response_class=HTMLResponse)
async def booking_edit_page(request: Request, booking_id: str, admin: dict = Depends(require_admin)):
    doc = await get_collection("bookings").find_one(_doc_id_query(booking_id))
    if not doc:
        raise HTTPException(status_code=404, detail="Booking not found")
    booking = _prepare_booking(doc)
    return templates.TemplateResponse(
        "admin/bookings/form.html",
        _booking_context(
            request,
            admin,
            title=f"Edit {booking.get('booking_code', 'Booking')}",
            mode="edit",
            booking=booking,
            products=await _load_products(),
            vendors=await _load_vendors(),
            error=None,
        ),
    )


@router.post("/admin/bookings/{booking_id}/edit", response_class=HTMLResponse)
async def booking_update(
    request: Request,
    booking_id: str,
    booking_type: str = Form("custom"),
    status: str = Form("new"),
    customer_name: str = Form(...),
    customer_email: str = Form(None),
    customer_whatsapp: str = Form(None),
    product_slug: str = Form(None),
    package_slug: str = Form(None),
    vendor_slug: str = Form(None),
    travel_date: str = Form(None),
    pickup_location: str = Form(None),
    dropoff_location: str = Form(None),
    guest_count: str = Form("1"),
    notes: str = Form(None),
    admin_notes: str = Form(None),
    admin: dict = Depends(require_admin),
):
    collection = get_collection("bookings")
    existing = await collection.find_one(_doc_id_query(booking_id))
    if not existing:
        raise HTTPException(status_code=404, detail="Booking not found")
    if existing.get("service_type") in TRANSPORT_SERVICE_TYPES:
        next_status = _normalise_status(status)
        now = _now()
        update_doc: dict[str, Any] = {"status": next_status, "admin_notes": _clean(admin_notes), "updated_at": now}
        if next_status == "completed":
            update_doc.update({"completed_at": now, "assignment.status": "completed", "assignment.search_stopped": True})
        elif next_status == "cancelled":
            update_doc.update({"cancelled_at": now, "assignment.status": "cancelled", "assignment.search_stopped": True})
        if next_status != existing.get("status"):
            update_doc["status_history"] = [
                *(existing.get("status_history") or []),
                {"status": next_status, "at": now, "by": admin.get("sub") or "admin", "note": "Status changed from admin form"},
            ]
        await collection.update_one({"_id": existing["_id"]}, {"$set": update_doc})
        if next_status in {"completed", "cancelled"}:
            await get_collection("driver_job_offers").update_many(
                {"booking_id": existing["_id"], "status": "offered"},
                {"$set": {"status": "cancelled", "cancelled_reason": f"admin_marked_{next_status}", "cancelled_at": now, "updated_at": now}},
            )
        code = existing.get("booking_code") or str(existing["_id"])
        return RedirectResponse(url=f"/admin/bookings/{code}?updated=1", status_code=303)
    data = dict(locals())
    doc = await _build_booking_doc(data, existing=existing)
    if doc["status"] != existing.get("status"):
        doc["status_history"] = [*(existing.get("status_history") or []), {"status": doc["status"], "at": _now(), "by": admin.get("sub") or "admin", "note": "Status changed from edit form"}]
    await collection.update_one({"_id": existing["_id"]}, {"$set": doc})
    code = existing.get("booking_code") or str(existing["_id"])
    return RedirectResponse(url=f"/admin/bookings/{code}?updated=1", status_code=303)


@router.post("/admin/bookings/{booking_id}/status", response_class=HTMLResponse)
async def booking_status_update(
    booking_id: str,
    status: str = Form(...),
    admin_notes: str = Form(None),
    admin: dict = Depends(require_admin),
):
    collection = get_collection("bookings")
    existing = await collection.find_one(_doc_id_query(booking_id))
    if not existing:
        raise HTTPException(status_code=404, detail="Booking not found")
    next_status = _normalise_status(status)
    now = _now()
    history = [*(existing.get("status_history") or []), {"status": next_status, "at": now, "by": admin.get("sub") or "admin", "note": _clean(admin_notes) or "Status updated"}]
    update_doc = {"status": next_status, "status_history": history, "updated_at": now}
    if next_status == "completed":
        update_doc.update({"completed_at": now, "assignment.status": "completed", "assignment.search_stopped": True})
    elif next_status == "cancelled":
        update_doc.update({"cancelled_at": now, "assignment.status": "cancelled", "assignment.search_stopped": True})
    if admin_notes is not None:
        update_doc["admin_notes"] = _clean(admin_notes)
    await collection.update_one({"_id": existing["_id"]}, {"$set": update_doc})
    if next_status in {"completed", "cancelled"}:
        await get_collection("driver_job_offers").update_many(
            {"booking_id": existing["_id"], "status": "offered"},
            {"$set": {"status": "cancelled", "cancelled_reason": f"admin_marked_{next_status}", "cancelled_at": now, "updated_at": now}},
        )
        await get_collection("booking_status_logs").insert_one({
            "booking_id": existing["_id"],
            "driver_id": existing.get("driver_id"),
            "status": next_status,
            "note": _clean(admin_notes) or f"Booking marked {next_status} by admin",
            "created_at": now,
            "updated_at": now,
        })
    code = existing.get("booking_code") or str(existing["_id"])
    return RedirectResponse(url=f"/admin/bookings/{code}?status_updated=1", status_code=303)


@router.post("/admin/bookings/{booking_id}/search-driver-again", response_class=HTMLResponse)
async def booking_search_driver_again(
    booking_id: str,
    admin: dict = Depends(require_admin),
):
    collection = get_collection("bookings")
    existing = await collection.find_one(_doc_id_query(booking_id))
    if not existing:
        raise HTTPException(status_code=404, detail="Booking not found")

    from app.services.driver_assignment_service import restart_driver_search

    admin_id = str(admin.get("sub") or admin.get("email") or "admin")
    result = await restart_driver_search(existing["_id"], requested_by=admin_id)
    now = _now()
    reason = str(result.get("reason") or "unknown")
    cycle = result.get("search_cycle")
    driver_name = None
    if result.get("driver_id") and ObjectId.is_valid(str(result["driver_id"])):
        driver = await get_collection("driver_users").find_one({"_id": ObjectId(result["driver_id"])}, {"name": 1})
        driver_name = (driver or {}).get("name")

    note = f"Driver search cycle {cycle or '-'} started by admin: {reason}"
    if driver_name:
        note += f" ({driver_name})"
    await collection.update_one(
        {"_id": existing["_id"]},
        {
            "$push": {
                "status_history": {"status": "driver_search_restarted", "at": now, "by": admin_id, "note": note},
                "assignment.search_history": {"cycle": cycle, "at": now, "by": admin_id, "result": reason, "driver_id": result.get("driver_id")},
            }
        },
    )
    await get_collection("booking_status_logs").insert_one({
        "booking_id": existing["_id"],
        "status": "driver_search_restarted",
        "note": note,
        "created_at": now,
        "updated_at": now,
    })

    code = existing.get("booking_code") or str(existing["_id"])
    query = urlencode({"driver_search": reason, "driver": driver_name or "", "cycle": cycle or ""})
    return RedirectResponse(url=f"/admin/bookings/{code}?{query}", status_code=303)


@router.post("/api/bookings/inquiry")
async def public_booking_inquiry(request: Request):
    content_type = request.headers.get("content-type", "")
    if "application/json" in content_type:
        payload = await request.json()
    else:
        form = await request.form()
        payload = dict(form)

    doc = await _build_booking_doc({**payload, "source": payload.get("source") or "public"})
    created = await _insert_booking(doc)
    return JSONResponse({
        "ok": True,
        "booking_code": created.get("booking_code"),
        "status": created.get("status"),
        "message": "Inquiry received. Bro Dewata will follow up shortly.",
    })
