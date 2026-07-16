from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, File, Form, UploadFile
from pydantic import BaseModel, Field

from app.core.auth_driver import require_driver
from app.services import driver_onboarding_service as onboarding


router = APIRouter()


class DriverRegisterRequest(BaseModel):
    first_name: str = Field(..., min_length=1)
    last_name: str = ""
    phone: str = Field(..., min_length=5)
    email: Optional[str] = None
    password: str = Field(..., min_length=8)
    city: str = ""
    area: str = "Bali"
    referral_code: Optional[str] = None
    terms_accepted: bool


class DriverTypeRequest(BaseModel):
    driver_type: str


class DriverServicesRequest(BaseModel):
    service_types: list[str] = Field(default_factory=list)


class EmergencyContactRequest(BaseModel):
    name: str
    relationship: str = ""
    phone: str
    address: str = ""


class AccessibilityRequest(BaseModel):
    has_disability: bool = False
    disability_type: Optional[str] = None
    note: str = ""


class VehicleRequest(BaseModel):
    type: str
    brand: str
    model: str
    color: str = ""
    year: Optional[int] = None
    plate_number: str
    tier_id: str
    max_pax: int = 0
    max_luggage: int = 0
    services: dict[str, bool] = Field(default_factory=dict)


@router.post("/auth/register")
async def register_driver(payload: DriverRegisterRequest):
    return await onboarding.register_driver(payload.model_dump())


@router.get("/onboarding/status")
async def get_onboarding_status(driver: dict = Depends(require_driver)):
    driver_id = driver.get("driver_id")
    data = await onboarding.get_onboarding_status(driver_id)
    return {"ok": True, "data": data}


@router.get("/onboarding/requirements")
async def get_onboarding_requirements(driver: dict = Depends(require_driver)):
    driver_id = driver.get("driver_id")
    data = await onboarding.get_requirements(driver_id)
    return {"ok": True, "data": data}


@router.patch("/onboarding/driver-type")
async def set_driver_type(payload: DriverTypeRequest, driver: dict = Depends(require_driver)):
    driver_id = driver.get("driver_id")
    data = await onboarding.set_driver_type(driver_id, payload.driver_type)
    return {"ok": True, "data": data}


@router.patch("/onboarding/services")
async def set_services(payload: DriverServicesRequest, driver: dict = Depends(require_driver)):
    driver_id = driver.get("driver_id")
    data = await onboarding.set_services(driver_id, payload.service_types)
    return {"ok": True, "data": data}


@router.patch("/onboarding/emergency-contact")
async def set_emergency_contact(payload: EmergencyContactRequest, driver: dict = Depends(require_driver)):
    driver_id = driver.get("driver_id")
    data = await onboarding.set_emergency_contact(driver_id, payload.model_dump())
    return {"ok": True, "data": data}


@router.patch("/onboarding/accessibility")
async def set_accessibility(payload: AccessibilityRequest, driver: dict = Depends(require_driver)):
    driver_id = driver.get("driver_id")
    data = await onboarding.set_accessibility(driver_id, payload.model_dump())
    return {"ok": True, "data": data}


@router.patch("/onboarding/vehicle")
async def set_vehicle(payload: VehicleRequest, driver: dict = Depends(require_driver)):
    driver_id = driver.get("driver_id")
    data = await onboarding.set_vehicle(driver_id, payload.model_dump())
    return {"ok": True, "data": data}


@router.post("/onboarding/documents")
async def upload_document(
    document_type: str = Form(...),
    file: UploadFile = File(...),
    expires_at: Optional[str] = Form(None),
    driver: dict = Depends(require_driver),
):
    driver_id = driver.get("driver_id")
    data = await onboarding.upload_document(driver_id, document_type, file, expires_at)
    return {"ok": True, "message": "Document uploaded.", "data": data}


@router.post("/onboarding/submit")
async def submit_onboarding(driver: dict = Depends(require_driver)):
    driver_id = driver.get("driver_id")
    return await onboarding.submit_onboarding(driver_id)
