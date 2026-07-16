from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from bson import ObjectId
from fastapi import HTTPException, UploadFile
from pymongo import ReturnDocument

from app.core.database import get_collection
from app.core.security import create_access_token, create_refresh_token, hash_password


DRIVER_TYPES = {"with_unit", "driver_only"}
SERVICE_TYPES = {"airport_transfer", "private_drop_off", "tour_package", "car_rental", "multi_day_tour"}
REQUIREMENT_VALUES = {"mandatory", "optional", "disabled"}
DOCUMENT_TYPES = {
    "profile_photo",
    "selfie_with_id_card",
    "id_card_photo",
    "driver_license",
    "skck",
    "vehicle_registration",  # STNK
    "vehicle_front_photo",
    "vehicle_back_photo",
    "vehicle_interior_photo",
}
VEHICLE_DOCUMENT_TYPES = {"vehicle_registration", "vehicle_front_photo", "vehicle_back_photo", "vehicle_interior_photo"}

DEFAULT_REQUIREMENTS: list[dict[str, Any]] = [
    # Driver only
    {"driver_type": "driver_only", "document_type": "profile_photo", "label": "Foto Profil", "requirement": "mandatory", "has_expiry_date": False, "expiry_required": False, "sort_order": 10},
    {"driver_type": "driver_only", "document_type": "selfie_with_id_card", "label": "Foto Diri Memegang KTP", "requirement": "mandatory", "has_expiry_date": False, "expiry_required": False, "sort_order": 20},
    {"driver_type": "driver_only", "document_type": "id_card_photo", "label": "KTP", "requirement": "mandatory", "has_expiry_date": False, "expiry_required": False, "sort_order": 30},
    {"driver_type": "driver_only", "document_type": "driver_license", "label": "SIM A", "requirement": "mandatory", "has_expiry_date": True, "expiry_required": False, "sort_order": 40},
    {"driver_type": "driver_only", "document_type": "skck", "label": "SKCK", "requirement": "optional", "has_expiry_date": True, "expiry_required": False, "sort_order": 50},
    # Driver with unit
    {"driver_type": "with_unit", "document_type": "profile_photo", "label": "Foto Profil", "requirement": "mandatory", "has_expiry_date": False, "expiry_required": False, "sort_order": 10},
    {"driver_type": "with_unit", "document_type": "selfie_with_id_card", "label": "Foto Diri Memegang KTP", "requirement": "mandatory", "has_expiry_date": False, "expiry_required": False, "sort_order": 20},
    {"driver_type": "with_unit", "document_type": "id_card_photo", "label": "KTP", "requirement": "mandatory", "has_expiry_date": False, "expiry_required": False, "sort_order": 30},
    {"driver_type": "with_unit", "document_type": "driver_license", "label": "SIM A", "requirement": "mandatory", "has_expiry_date": True, "expiry_required": False, "sort_order": 40},
    {"driver_type": "with_unit", "document_type": "skck", "label": "SKCK", "requirement": "optional", "has_expiry_date": True, "expiry_required": False, "sort_order": 50},
    {"driver_type": "with_unit", "document_type": "vehicle_registration", "label": "STNK", "requirement": "mandatory", "has_expiry_date": True, "expiry_required": False, "sort_order": 60},
    {"driver_type": "with_unit", "document_type": "vehicle_front_photo", "label": "Foto Kendaraan Depan", "requirement": "optional", "has_expiry_date": False, "expiry_required": False, "sort_order": 70},
    {"driver_type": "with_unit", "document_type": "vehicle_back_photo", "label": "Foto Kendaraan Belakang", "requirement": "optional", "has_expiry_date": False, "expiry_required": False, "sort_order": 80},
    {"driver_type": "with_unit", "document_type": "vehicle_interior_photo", "label": "Foto Interior Kendaraan", "requirement": "optional", "has_expiry_date": False, "expiry_required": False, "sort_order": 90},
]


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def normalize_phone(value: str | None) -> str:
    digits = re.sub(r"\D+", "", str(value or ""))
    if not digits:
        return ""
    if digits.startswith("0"):
        digits = "62" + digits[1:]
    elif digits.startswith("8"):
        digits = "62" + digits
    return digits


def normalize_plate(value: str | None) -> str:
    return re.sub(r"\s+", " ", str(value or "").strip().upper())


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


def _clean_text(value: Any) -> str:
    return str(value or "").strip()


def _parse_date(value: str | None) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        if len(text) == 10:
            return datetime.fromisoformat(text).replace(tzinfo=timezone.utc)
        return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(timezone.utc)
    except Exception as exc:
        raise HTTPException(status_code=422, detail="Invalid expires_at. Use YYYY-MM-DD.") from exc


def _public_driver(driver: dict[str, Any]) -> dict[str, Any]:
    cleaned = dict(driver)
    cleaned["_id"] = str(cleaned.get("_id"))
    cleaned.pop("hashed_password", None)
    return _serialize(cleaned)


async def initialize_driver_onboarding_indexes() -> None:
    drivers = get_collection("driver_users")
    await drivers.create_index("driver_type")
    await drivers.create_index("service_types")
    await drivers.create_index("onboarding_status")
    await drivers.create_index("vehicle.plate_number", unique=True, sparse=True)

    docs = get_collection("driver_documents")
    await docs.create_index("driver_id")
    await docs.create_index("document_type")
    await docs.create_index([("driver_id", 1), ("document_type", 1)], unique=True)
    await docs.create_index("status")
    await docs.create_index("expires_at")

    reqs = get_collection("driver_verification_requirements")
    await reqs.create_index([("driver_type", 1), ("document_type", 1)], unique=True)
    await reqs.create_index("requirement")
    await reqs.create_index("is_active")
    await seed_default_requirements()


async def seed_default_requirements() -> None:
    reqs = get_collection("driver_verification_requirements")
    now = now_utc()
    for item in DEFAULT_REQUIREMENTS:
        doc = {
            **item,
            "is_active": True,
            "created_at": now,
            "updated_at": now,
        }
        await reqs.update_one(
            {"driver_type": item["driver_type"], "document_type": item["document_type"]},
            {"$setOnInsert": doc},
            upsert=True,
        )


async def get_driver_or_404(driver_id: str) -> dict[str, Any]:
    if not ObjectId.is_valid(str(driver_id)):
        raise HTTPException(status_code=400, detail="Invalid driver id")
    driver = await get_collection("driver_users").find_one({"_id": ObjectId(str(driver_id))})
    if not driver:
        raise HTTPException(status_code=404, detail="Driver not found")
    return driver


async def register_driver(payload: dict[str, Any]) -> dict[str, Any]:
    await seed_default_requirements()
    first_name = _clean_text(payload.get("first_name"))
    last_name = _clean_text(payload.get("last_name"))
    full_name = _clean_text(payload.get("name")) or " ".join(part for part in [first_name, last_name] if part).strip()
    email = _clean_text(payload.get("email")).lower() or None
    phone = normalize_phone(payload.get("phone"))
    password = str(payload.get("password") or "")

    if not full_name:
        raise HTTPException(status_code=422, detail="Driver name is required")
    if not phone:
        raise HTTPException(status_code=422, detail="Phone is required")
    if len(password) < 8:
        raise HTTPException(status_code=422, detail="Password must be at least 8 characters")
    if payload.get("terms_accepted") is not True:
        raise HTTPException(status_code=422, detail="Terms must be accepted")

    col = get_collection("driver_users")
    if await col.find_one({"phone": phone}, {"_id": 1}):
        raise HTTPException(status_code=400, detail="Phone already registered")
    if email and await col.find_one({"email": email}, {"_id": 1}):
        raise HTTPException(status_code=400, detail="Email already registered")

    now = now_utc()
    doc = {
        "role": "driver",
        "first_name": first_name,
        "last_name": last_name,
        "name": full_name,
        "email": email,
        "phone": phone,
        "hashed_password": hash_password(password),
        "city": _clean_text(payload.get("city")),
        "area": _clean_text(payload.get("area")) or "Bali",
        "referral_code": _clean_text(payload.get("referral_code")) or None,
        "terms_accepted": True,
        "terms_accepted_at": now,
        "status": "pending",
        "verification_status": "pending",
        "onboarding_status": "in_progress",
        "is_active": False,
        "is_online": False,
        "service_types": [],
        "created_at": now,
        "updated_at": now,
    }
    result = await col.insert_one(doc)
    doc["_id"] = result.inserted_id

    token_data = {"sub": email or phone, "role": "driver", "driver_id": str(result.inserted_id)}
    return {
        "ok": True,
        "message": "Driver registration started.",
        "data": _public_driver(doc),
        "access_token": create_access_token(token_data),
        "refresh_token": create_refresh_token(token_data),
    }


async def set_driver_type(driver_id: str, driver_type: str) -> dict[str, Any]:
    driver_type = _clean_text(driver_type)
    if driver_type not in DRIVER_TYPES:
        raise HTTPException(status_code=422, detail="Invalid driver_type")
    update: dict[str, Any] = {"driver_type": driver_type, "updated_at": now_utc()}
    unset: dict[str, str] = {}
    if driver_type == "driver_only":
        update["vehicle"] = None
    result = await get_collection("driver_users").find_one_and_update(
        {"_id": ObjectId(str(driver_id))},
        {"$set": update, **({"$unset": unset} if unset else {})},
        return_document=ReturnDocument.AFTER,
    )
    if not result:
        raise HTTPException(status_code=404, detail="Driver not found")
    return _public_driver(result)


async def set_services(driver_id: str, service_types: list[str]) -> dict[str, Any]:
    clean = []
    for service in service_types or []:
        service = _clean_text(service)
        if service and service not in clean:
            clean.append(service)
    if not clean:
        raise HTTPException(status_code=422, detail="At least one service type is required")
    invalid = [service for service in clean if service not in SERVICE_TYPES]
    if invalid:
        raise HTTPException(status_code=422, detail=f"Invalid service_types: {', '.join(invalid)}")

    services_map = {service: True for service in clean if service in {"airport_transfer", "private_drop_off", "tour_package"}}
    update: dict[str, Any] = {"service_types": clean, "updated_at": now_utc()}
    driver = await get_driver_or_404(driver_id)
    if driver.get("driver_type") == "with_unit" and isinstance(driver.get("vehicle"), dict):
        update["vehicle.services"] = services_map
    result = await get_collection("driver_users").find_one_and_update(
        {"_id": ObjectId(str(driver_id))},
        {"$set": update},
        return_document=ReturnDocument.AFTER,
    )
    return _public_driver(result)


async def set_emergency_contact(driver_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    phone = normalize_phone(payload.get("phone"))
    contact = {
        "name": _clean_text(payload.get("name")),
        "relationship": _clean_text(payload.get("relationship")),
        "phone": phone,
        "address": _clean_text(payload.get("address")),
    }
    if not contact["name"] or not contact["phone"]:
        raise HTTPException(status_code=422, detail="Emergency contact name and phone are required")
    result = await get_collection("driver_users").find_one_and_update(
        {"_id": ObjectId(str(driver_id))},
        {"$set": {"emergency_contact": contact, "updated_at": now_utc()}},
        return_document=ReturnDocument.AFTER,
    )
    return _public_driver(result)


async def set_accessibility(driver_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    has_disability = bool(payload.get("has_disability"))
    accessibility = {
        "has_disability": has_disability,
        "disability_type": _clean_text(payload.get("disability_type")) if has_disability else None,
        "note": _clean_text(payload.get("note")),
    }
    result = await get_collection("driver_users").find_one_and_update(
        {"_id": ObjectId(str(driver_id))},
        {"$set": {"accessibility": accessibility, "updated_at": now_utc()}},
        return_document=ReturnDocument.AFTER,
    )
    return _public_driver(result)


async def set_vehicle(driver_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    driver = await get_driver_or_404(driver_id)
    if driver.get("driver_type") != "with_unit":
        raise HTTPException(status_code=400, detail="Vehicle data is only required for driver with unit")

    plate = normalize_plate(payload.get("plate_number"))
    if not plate:
        raise HTTPException(status_code=422, detail="Plate number is required")
    existing = await get_collection("driver_users").find_one(
        {"_id": {"$ne": ObjectId(str(driver_id))}, "vehicle.plate_number": plate},
        {"_id": 1},
    )
    if existing:
        raise HTTPException(status_code=400, detail="Plate number already registered")

    required = ["type", "brand", "model", "tier_id"]
    missing = [key for key in required if not _clean_text(payload.get(key))]
    if missing:
        raise HTTPException(status_code=422, detail="Missing vehicle fields: " + ", ".join(missing))
    try:
        max_pax = int(payload.get("max_pax") or 0)
        max_luggage = int(payload.get("max_luggage") or 0)
        year = int(payload.get("year") or 0) or None
    except Exception as exc:
        raise HTTPException(status_code=422, detail="Invalid vehicle numeric fields") from exc
    if max_pax <= 0:
        raise HTTPException(status_code=422, detail="max_pax must be greater than 0")

    services = payload.get("services") or {}
    if not isinstance(services, dict):
        services = {}
    service_types = driver.get("service_types") or []
    service_map = {service: bool(services.get(service, service in service_types)) for service in ["airport_transfer", "private_drop_off", "tour_package"]}
    if not any(service_map.values()):
        raise HTTPException(status_code=422, detail="At least one vehicle service must be enabled")

    vehicle = {
        "type": _clean_text(payload.get("type")),
        "brand": _clean_text(payload.get("brand")),
        "model": _clean_text(payload.get("model")),
        "color": _clean_text(payload.get("color")),
        "year": year,
        "plate_number": plate,
        "tier_id": _clean_text(payload.get("tier_id")),
        "max_pax": max_pax,
        "max_luggage": max_luggage,
        "services": service_map,
        "status": "pending",
    }
    result = await get_collection("driver_users").find_one_and_update(
        {"_id": ObjectId(str(driver_id))},
        {"$set": {"vehicle": vehicle, "updated_at": now_utc()}},
        return_document=ReturnDocument.AFTER,
    )
    return _public_driver(result)


async def _requirements_for_type(driver_type: str) -> list[dict[str, Any]]:
    await seed_default_requirements()
    reqs = await get_collection("driver_verification_requirements").find(
        {"driver_type": driver_type, "is_active": {"$ne": False}, "requirement": {"$ne": "disabled"}}
    ).sort("sort_order", 1).to_list(length=100)
    return reqs


async def _latest_documents(driver_id: str) -> dict[str, dict[str, Any]]:
    docs = await get_collection("driver_documents").find({"driver_id": ObjectId(str(driver_id))}).to_list(length=100)
    return {str(doc.get("document_type")): doc for doc in docs}


async def get_requirements(driver_id: str) -> dict[str, Any]:
    driver = await get_driver_or_404(driver_id)
    driver_type = driver.get("driver_type") or "driver_only"
    if driver_type not in DRIVER_TYPES:
        driver_type = "driver_only"
    docs = await _latest_documents(driver_id)
    requirements = []
    for req in await _requirements_for_type(driver_type):
        doc = docs.get(req.get("document_type"))
        uploaded = bool(doc and doc.get("file_url") and doc.get("status") != "rejected")
        requirements.append(_serialize({
            "requirement_id": req.get("_id"),
            "driver_type": req.get("driver_type"),
            "document_type": req.get("document_type"),
            "label": req.get("label"),
            "requirement": req.get("requirement"),
            "has_expiry_date": bool(req.get("has_expiry_date")),
            "expiry_required": bool(req.get("expiry_required")),
            "uploaded": uploaded,
            "status": doc.get("status") if doc else None,
            "file_url": doc.get("file_url") if doc else None,
            "expires_at": doc.get("expires_at") if doc else None,
        }))
    missing = [item for item in requirements if item.get("requirement") == "mandatory" and not item.get("uploaded")]
    return {
        "driver_type": driver_type,
        "requirements": requirements,
        "can_submit_documents": not missing,
        "missing_documents": missing,
    }


async def upload_document(driver_id: str, document_type: str, file: UploadFile, expires_at: str | None = None) -> dict[str, Any]:
    document_type = _clean_text(document_type)
    if document_type not in DOCUMENT_TYPES:
        raise HTTPException(status_code=422, detail="Invalid document_type")
    driver = await get_driver_or_404(driver_id)
    driver_type = driver.get("driver_type") or "driver_only"
    if document_type in VEHICLE_DOCUMENT_TYPES and driver_type != "with_unit":
        raise HTTPException(status_code=400, detail="Vehicle documents are only for driver with unit")

    req = await get_collection("driver_verification_requirements").find_one({"driver_type": driver_type, "document_type": document_type})
    if req and (req.get("is_active") is False or req.get("requirement") == "disabled"):
        raise HTTPException(status_code=400, detail="This document is disabled by admin")
    if req and req.get("expiry_required") and not expires_at:
        raise HTTPException(status_code=422, detail="expires_at is required for this document")

    content_type = str(file.content_type or "").lower()
    if content_type and not content_type.startswith("image/"):
        raise HTTPException(status_code=422, detail="Only image files are allowed")

    from app.services.r2_storage_service import upload_file_to_r2

    upload_result = await upload_file_to_r2(
        file,
        prefix=f"drivers/{driver_id}/documents",
        owner_slug=document_type,
        image_type=document_type,
    )
    label = (req or {}).get("label") or document_type.replace("_", " ").title()
    expiry_dt = _parse_date(expires_at)
    now = now_utc()
    doc_payload = {
        "driver_id": ObjectId(str(driver_id)),
        "document_type": document_type,
        "label": label,
        "file_url": upload_result.url,
        "storage_path": upload_result.r2_key,
        "filename": upload_result.filename,
        "mime_type": upload_result.mime_type,
        "file_size": upload_result.size_bytes,
        "width": upload_result.width,
        "height": upload_result.height,
        "status": "pending",
        "expires_at": expiry_dt,
        "uploaded_at": now,
        "updated_at": now,
        "reviewed_at": None,
        "reviewed_by": None,
        "rejection_reason": None,
    }
    result = await get_collection("driver_documents").find_one_and_update(
        {"driver_id": ObjectId(str(driver_id)), "document_type": document_type},
        {"$set": doc_payload, "$setOnInsert": {"created_at": now}},
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )
    set_driver_fields: dict[str, Any] = {"updated_at": now}
    if document_type == "profile_photo":
        set_driver_fields.update({"photo_url": upload_result.url, "avatar_url": upload_result.url})
    await get_collection("driver_users").update_one({"_id": ObjectId(str(driver_id))}, {"$set": set_driver_fields})
    return _serialize(result)


def _has_text(value: Any) -> bool:
    return bool(str(value or "").strip())


async def get_onboarding_status(driver_id: str) -> dict[str, Any]:
    driver = await get_driver_or_404(driver_id)
    driver_type = driver.get("driver_type")
    requirements_state = await get_requirements(driver_id)

    steps: dict[str, str] = {}
    steps["basic_profile"] = "completed" if _has_text(driver.get("name")) and _has_text(driver.get("phone")) else "missing"
    steps["driver_type"] = "completed" if driver_type in DRIVER_TYPES else "missing"
    steps["services"] = "completed" if isinstance(driver.get("service_types"), list) and driver.get("service_types") else "missing"
    emergency = driver.get("emergency_contact") or {}
    steps["emergency_contact"] = "completed" if _has_text(emergency.get("name")) and _has_text(emergency.get("phone")) else "missing"
    if driver_type == "with_unit":
        vehicle = driver.get("vehicle") or {}
        vehicle_ok = isinstance(vehicle, dict) and all(_has_text(vehicle.get(key)) for key in ["type", "brand", "model", "plate_number", "tier_id"]) and int(vehicle.get("max_pax") or 0) > 0
        steps["vehicle"] = "completed" if vehicle_ok else "missing"
    elif driver_type == "driver_only":
        steps["vehicle"] = "not_required"
    else:
        steps["vehicle"] = "missing"
    steps["documents"] = "completed" if requirements_state.get("can_submit_documents") else "missing"

    missing_steps = [key for key, value in steps.items() if value == "missing"]
    can_submit = not missing_steps
    return _serialize({
        "driver_id": driver.get("_id"),
        "driver_type": driver_type,
        "status": driver.get("status"),
        "verification_status": driver.get("verification_status"),
        "onboarding_status": driver.get("onboarding_status"),
        "is_active": driver.get("is_active"),
        "is_online": driver.get("is_online"),
        "steps": steps,
        "can_submit": can_submit,
        "missing_steps": missing_steps,
        "missing_requirements": requirements_state.get("missing_documents") or [],
    })


async def submit_onboarding(driver_id: str) -> dict[str, Any]:
    status_state = await get_onboarding_status(driver_id)
    if not status_state.get("can_submit"):
        return {
            "ok": False,
            "message": "Required onboarding steps are missing.",
            "missing_steps": status_state.get("missing_steps") or [],
            "missing_requirements": status_state.get("missing_requirements") or [],
        }
    now = now_utc()
    result = await get_collection("driver_users").find_one_and_update(
        {"_id": ObjectId(str(driver_id))},
        {"$set": {"onboarding_status": "submitted", "status": "pending", "verification_status": "pending", "is_active": False, "is_online": False, "submitted_at": now, "updated_at": now}},
        return_document=ReturnDocument.AFTER,
    )
    return {"ok": True, "message": "Registration submitted for admin review.", "data": _public_driver(result)}


async def list_requirements(driver_type: str | None = None) -> list[dict[str, Any]]:
    await seed_default_requirements()
    query: dict[str, Any] = {}
    if driver_type:
        query["driver_type"] = driver_type
    items = await get_collection("driver_verification_requirements").find(query).sort([("driver_type", 1), ("sort_order", 1)]).to_list(length=200)
    return [_serialize(item) for item in items]


async def create_requirement(payload: dict[str, Any]) -> dict[str, Any]:
    driver_type = _clean_text(payload.get("driver_type"))
    document_type = _clean_text(payload.get("document_type"))
    requirement = _clean_text(payload.get("requirement") or "optional")
    if driver_type not in DRIVER_TYPES:
        raise HTTPException(status_code=422, detail="Invalid driver_type")
    if document_type not in DOCUMENT_TYPES:
        raise HTTPException(status_code=422, detail="Invalid document_type")
    if requirement not in REQUIREMENT_VALUES:
        raise HTTPException(status_code=422, detail="Invalid requirement")
    now = now_utc()
    doc = {
        "driver_type": driver_type,
        "document_type": document_type,
        "label": _clean_text(payload.get("label")) or document_type.replace("_", " ").title(),
        "requirement": requirement,
        "has_expiry_date": bool(payload.get("has_expiry_date")),
        "expiry_required": bool(payload.get("expiry_required")),
        "is_active": bool(payload.get("is_active", True)),
        "sort_order": int(payload.get("sort_order") or 100),
        "created_at": now,
        "updated_at": now,
    }
    try:
        result = await get_collection("driver_verification_requirements").insert_one(doc)
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Requirement already exists") from exc
    doc["_id"] = result.inserted_id
    return _serialize(doc)


async def update_requirement(requirement_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    if not ObjectId.is_valid(str(requirement_id)):
        raise HTTPException(status_code=400, detail="Invalid requirement id")
    allowed = {"label", "requirement", "has_expiry_date", "expiry_required", "is_active", "sort_order"}
    update = {key: value for key, value in payload.items() if key in allowed and value is not None}
    if "requirement" in update and update["requirement"] not in REQUIREMENT_VALUES:
        raise HTTPException(status_code=422, detail="Invalid requirement")
    if not update:
        raise HTTPException(status_code=422, detail="No fields to update")
    update["updated_at"] = now_utc()
    result = await get_collection("driver_verification_requirements").find_one_and_update(
        {"_id": ObjectId(str(requirement_id))},
        {"$set": update},
        return_document=ReturnDocument.AFTER,
    )
    if not result:
        raise HTTPException(status_code=404, detail="Requirement not found")
    return _serialize(result)


async def list_driver_documents(driver_id: str) -> list[dict[str, Any]]:
    if not ObjectId.is_valid(str(driver_id)):
        raise HTTPException(status_code=400, detail="Invalid driver id")
    items = await get_collection("driver_documents").find({"driver_id": ObjectId(str(driver_id))}).sort("uploaded_at", -1).to_list(length=100)
    return [_serialize(item) for item in items]


async def review_document(document_id: str, status: str, admin_id: str | None = None, reason: str | None = None) -> dict[str, Any]:
    if status not in {"approved", "rejected"}:
        raise HTTPException(status_code=422, detail="Invalid document review status")
    if not ObjectId.is_valid(str(document_id)):
        raise HTTPException(status_code=400, detail="Invalid document id")
    now = now_utc()
    result = await get_collection("driver_documents").find_one_and_update(
        {"_id": ObjectId(str(document_id))},
        {"$set": {"status": status, "reviewed_at": now, "reviewed_by": admin_id, "rejection_reason": reason or None, "updated_at": now}},
        return_document=ReturnDocument.AFTER,
    )
    if not result:
        raise HTTPException(status_code=404, detail="Document not found")
    return _serialize(result)


async def approve_driver(driver_id: str) -> dict[str, Any]:
    driver = await get_driver_or_404(driver_id)
    if not str(driver.get("photo_url") or driver.get("avatar_url") or "").strip():
        raise HTTPException(status_code=400, detail="Driver can only be approved after profile photo has been uploaded.")
    if driver.get("driver_type") == "with_unit" and not isinstance(driver.get("vehicle"), dict):
        raise HTTPException(status_code=400, detail="Driver with unit requires vehicle data.")
    now = now_utc()
    set_data = {
        "status": "approved",
        "verification_status": "approved",
        "onboarding_status": "approved",
        "is_active": True,
        "reviewed_at": now,
        "updated_at": now,
    }
    if driver.get("driver_type") == "with_unit":
        set_data["vehicle.status"] = "approved"
    result = await get_collection("driver_users").find_one_and_update(
        {"_id": ObjectId(str(driver_id))},
        {"$set": set_data},
        return_document=ReturnDocument.AFTER,
    )
    return _public_driver(result)


async def reject_driver(driver_id: str, reason: str | None = None) -> dict[str, Any]:
    await get_driver_or_404(driver_id)
    now = now_utc()
    result = await get_collection("driver_users").find_one_and_update(
        {"_id": ObjectId(str(driver_id))},
        {"$set": {"status": "rejected", "verification_status": "rejected", "onboarding_status": "rejected", "is_active": False, "is_online": False, "rejection_reason": reason or "", "reviewed_at": now, "updated_at": now}},
        return_document=ReturnDocument.AFTER,
    )
    return _public_driver(result)
