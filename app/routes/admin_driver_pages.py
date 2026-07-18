from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from bson import ObjectId
from fastapi import Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from app.core.auth import require_admin
from app.core.database import get_collection
from app.core.security import hash_password
from app.routes import admin as admin_routes

router = admin_routes.router
templates = admin_routes.templates

DRIVER_STATUSES = ["pending", "approved", "suspended", "rejected"]
VERIFICATION_STATUSES = ["pending", "approved", "rejected"]
ONBOARDING_STATUSES = ["in_progress", "submitted", "approved", "rejected"]


def _str_id(value: Any) -> str:
    return str(value) if value else ""


def _clean(value: Any) -> str:
    return str(value or "").strip()


def _bool(value: Any) -> bool:
    return str(value).lower() in {"1", "true", "yes", "on"}


def _int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except Exception:
        return default


def _choice(value: str | None, allowed: list[str], default: str) -> str:
    value = _clean(value).lower() or default
    return value if value in allowed else default


def _driver_status(value: str | None) -> str:
    return _choice(value, DRIVER_STATUSES, "pending")


def _verification_status(value: str | None) -> str:
    return _choice(value, VERIFICATION_STATUSES, "pending")


def _onboarding_status(value: str | None) -> str:
    return _choice(value, ONBOARDING_STATUSES, "in_progress")


def _driver_has_photo(doc: dict) -> bool:
    return bool(_clean(doc.get("photo_url") or doc.get("avatar_url")))


def _approval_photo_error() -> str:
    return "Driver can only be approved after a photo has been uploaded from the app."


def _driver_ready_for_online(doc: dict[str, Any]) -> bool:
    return (
        doc.get("status") == "approved"
        and doc.get("verification_status") == "approved"
        and doc.get("onboarding_status") == "approved"
        and doc.get("is_active") is True
    )


def _serialize_driver(doc: dict) -> dict:
    item = dict(doc)
    item["_id"] = _str_id(item.get("_id"))
    item.pop("hashed_password", None)
    item.setdefault("status", "approved" if item.get("is_active") else "pending")
    item.setdefault("verification_status", "approved" if item.get("status") == "approved" else "pending")
    item.setdefault("onboarding_status", "approved" if item.get("status") == "approved" else "in_progress")
    item.setdefault("vehicle", {})
    item.setdefault("bank_account", {})
    item.setdefault("services", (item.get("vehicle") or {}).get("services") or {})
    item["ready_for_online"] = _driver_ready_for_online(item)
    return item


async def _load_tiers() -> list[dict]:
    docs = await get_collection("master_tiers").find({"is_active": {"$ne": False}}).sort("sort_order", 1).to_list(length=100)
    out = []
    for doc in docs:
        out.append({
            "id": doc.get("id") or doc.get("id_slug") or _str_id(doc.get("_id")),
            "label": doc.get("label") or doc.get("name") or doc.get("id") or "Tier",
            "description": doc.get("description") or "",
        })
    return out


async def _load_driver(driver_id: str) -> dict:
    try:
        obj_id = ObjectId(driver_id)
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid driver id") from exc
    doc = await get_collection("driver_users").find_one({"_id": obj_id})
    if not doc:
        raise HTTPException(status_code=404, detail="Driver not found")
    return _serialize_driver(doc)


def _redirect(path: str) -> RedirectResponse:
    return RedirectResponse(url=path, status_code=303)


def _approval_state(final_status: str, verification_status: str, onboarding_status: str) -> dict[str, Any]:
    """Keep admin approval fields consistent with driver app online guard."""
    now = datetime.now(timezone.utc)
    state: dict[str, Any] = {
        "status": final_status,
        "updated_at": now,
    }

    if final_status == "approved":
        state.update(
            {
                "verification_status": "approved",
                "onboarding_status": "approved",
                "is_active": True,
                "is_online": False,
                "vehicle.status": "approved",
                "approved_at": now,
            }
        )
    elif final_status == "rejected":
        state.update(
            {
                "verification_status": "rejected",
                "onboarding_status": "rejected",
                "is_active": False,
                "is_online": False,
                "vehicle.status": "rejected",
                "rejected_at": now,
            }
        )
    elif final_status == "suspended":
        state.update(
            {
                "verification_status": verification_status or "approved",
                "onboarding_status": onboarding_status or "approved",
                "is_active": False,
                "is_online": False,
                "vehicle.status": "suspended",
                "suspended_at": now,
            }
        )
    else:
        state.update(
            {
                "verification_status": verification_status or "pending",
                "onboarding_status": onboarding_status or "in_progress",
                "is_active": False,
                "is_online": False,
                "vehicle.status": "pending",
            }
        )
    return state


def _driver_doc_from_form(
    *,
    name: str,
    email: str | None,
    phone: str,
    password: str | None,
    status: str,
    verification_status: str | None,
    onboarding_status: str | None,
    photo_url: str | None,
    address: str | None,
    emergency_contact: str | None,
    vehicle_type: str | None,
    brand: str | None,
    model: str | None,
    color: str | None,
    year: str | None,
    plate_number: str | None,
    tier_id: str | None,
    max_pax: str | None,
    max_luggage: str | None,
    airport_transfer: str | None,
    private_drop_off: str | None,
) -> dict:
    final_status = _driver_status(status)
    final_verification_status = _verification_status(verification_status)
    final_onboarding_status = _onboarding_status(onboarding_status)
    approval_state = _approval_state(final_status, final_verification_status, final_onboarding_status)

    vehicle = {
        "type": _clean(vehicle_type) or "MPV",
        "brand": _clean(brand),
        "model": _clean(model),
        "color": _clean(color),
        "year": _int(year),
        "plate_number": _clean(plate_number).upper(),
        "tier_id": _clean(tier_id),
        "max_pax": _int(max_pax, 4),
        "max_luggage": _int(max_luggage, 2),
        "services": {
            "airport_transfer": _bool(airport_transfer),
            "private_drop_off": _bool(private_drop_off),
        },
        "status": approval_state.get("vehicle.status", final_status),
    }
    doc = {
        "name": _clean(name),
        "email": _clean(email).lower() or None,
        "phone": _clean(phone),
        "photo_url": _clean(photo_url),
        "address": _clean(address),
        "emergency_contact": _clean(emergency_contact),
        "role": "driver",
        "vehicle": vehicle,
        "updated_at": approval_state.get("updated_at"),
    }
    doc.update({key: value for key, value in approval_state.items() if key != "vehicle.status"})
    if password:
        doc["hashed_password"] = hash_password(password)
    return doc


@router.get("/drivers", response_class=HTMLResponse)
async def drivers_list(request: Request, status: str = "all", q: str = "", admin: dict = Depends(require_admin)):
    query: dict[str, Any] = {}
    if status != "all":
        query["status"] = status
    if q.strip():
        rx = {"$regex": q.strip(), "$options": "i"}
        query["$or"] = [{"name": rx}, {"phone": rx}, {"email": rx}, {"vehicle.plate_number": rx}, {"vehicle.model": rx}]
    docs = await get_collection("driver_users").find(query).sort("updated_at", -1).to_list(length=500)
    drivers = [_serialize_driver(doc) for doc in docs]
    col = get_collection("driver_users")
    stats = {
        "total": await col.count_documents({}),
        "approved": await col.count_documents({"status": "approved"}),
        "pending": await col.count_documents({"status": "pending"}),
        "online": await col.count_documents({"is_online": True}),
    }
    return templates.TemplateResponse("admin/drivers/list.html", {"request": request, "admin": admin, "drivers": drivers, "stats": stats, "current_status": status, "current_q": q})


@router.get("/drivers/create", response_class=HTMLResponse)
async def driver_create_page(request: Request, admin: dict = Depends(require_admin)):
    return templates.TemplateResponse("admin/drivers/form.html", {"request": request, "admin": admin, "mode": "create", "driver": {}, "tiers": await _load_tiers(), "statuses": DRIVER_STATUSES, "verification_statuses": VERIFICATION_STATUSES, "onboarding_statuses": ONBOARDING_STATUSES, "error": None})


@router.post("/drivers/create")
async def driver_create(request: Request, admin: dict = Depends(require_admin), name: str = Form(...), phone: str = Form(...), email: str = Form(""), password: str = Form(...), status: str = Form("pending"), verification_status: str = Form("pending"), onboarding_status: str = Form("in_progress"), photo_url: str = Form(""), address: str = Form(""), emergency_contact: str = Form(""), vehicle_type: str = Form("MPV"), brand: str = Form(""), model: str = Form(""), color: str = Form(""), year: str = Form(""), plate_number: str = Form(""), tier_id: str = Form(""), max_pax: str = Form("4"), max_luggage: str = Form("2"), airport_transfer: str = Form(None), private_drop_off: str = Form(None)):
    col = get_collection("driver_users")
    if await col.find_one({"phone": _clean(phone)}):
        return templates.TemplateResponse("admin/drivers/form.html", {"request": request, "admin": admin, "mode": "create", "driver": {}, "tiers": await _load_tiers(), "statuses": DRIVER_STATUSES, "verification_statuses": VERIFICATION_STATUSES, "onboarding_statuses": ONBOARDING_STATUSES, "error": "Phone already registered"})
    if email and await col.find_one({"email": _clean(email).lower()}):
        return templates.TemplateResponse("admin/drivers/form.html", {"request": request, "admin": admin, "mode": "create", "driver": {}, "tiers": await _load_tiers(), "statuses": DRIVER_STATUSES, "verification_statuses": VERIFICATION_STATUSES, "onboarding_statuses": ONBOARDING_STATUSES, "error": "Email already registered"})
    doc = _driver_doc_from_form(name=name, email=email, phone=phone, password=password, status=status, verification_status=verification_status, onboarding_status=onboarding_status, photo_url=photo_url, address=address, emergency_contact=emergency_contact, vehicle_type=vehicle_type, brand=brand, model=model, color=color, year=year, plate_number=plate_number, tier_id=tier_id, max_pax=max_pax, max_luggage=max_luggage, airport_transfer=airport_transfer, private_drop_off=private_drop_off)
    if doc["status"] == "approved" and not _driver_has_photo(doc):
        return templates.TemplateResponse("admin/drivers/form.html", {"request": request, "admin": admin, "mode": "create", "driver": _serialize_driver(doc), "tiers": await _load_tiers(), "statuses": DRIVER_STATUSES, "verification_statuses": VERIFICATION_STATUSES, "onboarding_statuses": ONBOARDING_STATUSES, "error": _approval_photo_error()})
    doc["created_at"] = datetime.now(timezone.utc)
    result = await col.insert_one(doc)
    return _redirect(f"/admin/drivers/{result.inserted_id}?created=1")


@router.get("/drivers/{driver_id}", response_class=HTMLResponse)
async def driver_detail(request: Request, driver_id: str, admin: dict = Depends(require_admin)):
    driver = await _load_driver(driver_id)
    return templates.TemplateResponse("admin/drivers/detail.html", {"request": request, "admin": admin, "driver": driver})


@router.get("/drivers/{driver_id}/edit", response_class=HTMLResponse)
async def driver_edit_page(request: Request, driver_id: str, admin: dict = Depends(require_admin)):
    driver = await _load_driver(driver_id)
    return templates.TemplateResponse("admin/drivers/form.html", {"request": request, "admin": admin, "mode": "edit", "driver": driver, "tiers": await _load_tiers(), "statuses": DRIVER_STATUSES, "verification_statuses": VERIFICATION_STATUSES, "onboarding_statuses": ONBOARDING_STATUSES, "error": None})


@router.post("/drivers/{driver_id}/edit")
async def driver_edit(driver_id: str, request: Request, admin: dict = Depends(require_admin), name: str = Form(...), phone: str = Form(...), email: str = Form(""), password: str = Form(""), status: str = Form("pending"), verification_status: str = Form("pending"), onboarding_status: str = Form("in_progress"), photo_url: str = Form(""), address: str = Form(""), emergency_contact: str = Form(""), vehicle_type: str = Form("MPV"), brand: str = Form(""), model: str = Form(""), color: str = Form(""), year: str = Form(""), plate_number: str = Form(""), tier_id: str = Form(""), max_pax: str = Form("4"), max_luggage: str = Form("2"), airport_transfer: str = Form(None), private_drop_off: str = Form(None)):
    try:
        obj_id = ObjectId(driver_id)
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid driver id") from exc
    doc = _driver_doc_from_form(name=name, email=email, phone=phone, password=password or None, status=status, verification_status=verification_status, onboarding_status=onboarding_status, photo_url=photo_url, address=address, emergency_contact=emergency_contact, vehicle_type=vehicle_type, brand=brand, model=model, color=color, year=year, plate_number=plate_number, tier_id=tier_id, max_pax=max_pax, max_luggage=max_luggage, airport_transfer=airport_transfer, private_drop_off=private_drop_off)
    if doc["status"] == "approved" and not _driver_has_photo(doc):
        doc["_id"] = driver_id
        return templates.TemplateResponse("admin/drivers/form.html", {"request": request, "admin": admin, "mode": "edit", "driver": _serialize_driver(doc), "tiers": await _load_tiers(), "statuses": DRIVER_STATUSES, "verification_statuses": VERIFICATION_STATUSES, "onboarding_statuses": ONBOARDING_STATUSES, "error": _approval_photo_error()})
    result = await get_collection("driver_users").update_one({"_id": obj_id}, {"$set": doc})
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Driver not found")
    return _redirect(f"/admin/drivers/{driver_id}?updated=1")


@router.post("/drivers/{driver_id}/status")
async def driver_status(driver_id: str, status: str = Form(...), admin: dict = Depends(require_admin)):
    try:
        obj_id = ObjectId(driver_id)
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid driver id") from exc
    final_status = _driver_status(status)
    existing = await get_collection("driver_users").find_one({"_id": obj_id})
    if not existing:
        raise HTTPException(status_code=404, detail="Driver not found")
    if final_status == "approved" and not _driver_has_photo(existing):
        raise HTTPException(status_code=400, detail=_approval_photo_error())
    approval_state = _approval_state(
        final_status,
        _verification_status(existing.get("verification_status")),
        _onboarding_status(existing.get("onboarding_status")),
    )
    update = {key: value for key, value in approval_state.items() if key != "vehicle.status"}
    if approval_state.get("vehicle.status"):
        update["vehicle.status"] = approval_state["vehicle.status"]
    await get_collection("driver_users").update_one({"_id": obj_id}, {"$set": update})
    return _redirect(f"/admin/drivers/{driver_id}?status_updated=1")
