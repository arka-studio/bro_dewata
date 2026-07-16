from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.core.auth import require_admin
from app.services import driver_onboarding_service as onboarding


router = APIRouter()


class RequirementCreateRequest(BaseModel):
    driver_type: str
    document_type: str
    label: str = ""
    requirement: str = "optional"
    has_expiry_date: bool = False
    expiry_required: bool = False
    is_active: bool = True
    sort_order: int = 100


class RequirementUpdateRequest(BaseModel):
    label: Optional[str] = None
    requirement: Optional[str] = None
    has_expiry_date: Optional[bool] = None
    expiry_required: Optional[bool] = None
    is_active: Optional[bool] = None
    sort_order: Optional[int] = None


class RejectRequest(BaseModel):
    reason: str = ""


@router.get("/driver-verification-requirements")
async def list_driver_verification_requirements(driver_type: Optional[str] = None, admin: dict = Depends(require_admin)):
    items = await onboarding.list_requirements(driver_type)
    return {"ok": True, "items": items, "total": len(items)}


@router.post("/driver-verification-requirements")
async def create_driver_verification_requirement(payload: RequirementCreateRequest, admin: dict = Depends(require_admin)):
    data = await onboarding.create_requirement(payload.model_dump())
    return {"ok": True, "data": data}


@router.patch("/driver-verification-requirements/{requirement_id}")
async def update_driver_verification_requirement(requirement_id: str, payload: RequirementUpdateRequest, admin: dict = Depends(require_admin)):
    data = await onboarding.update_requirement(requirement_id, payload.model_dump(exclude_unset=True))
    return {"ok": True, "data": data}


@router.get("/drivers/{driver_id}/documents")
async def list_driver_documents(driver_id: str, admin: dict = Depends(require_admin)):
    items = await onboarding.list_driver_documents(driver_id)
    return {"ok": True, "items": items, "total": len(items)}


@router.post("/driver-documents/{document_id}/approve")
async def approve_driver_document(document_id: str, admin: dict = Depends(require_admin)):
    admin_id = str(admin.get("sub") or admin.get("id") or admin.get("email") or "admin")
    data = await onboarding.review_document(document_id, "approved", admin_id=admin_id)
    return {"ok": True, "data": data}


@router.post("/driver-documents/{document_id}/reject")
async def reject_driver_document(document_id: str, payload: RejectRequest, admin: dict = Depends(require_admin)):
    admin_id = str(admin.get("sub") or admin.get("id") or admin.get("email") or "admin")
    data = await onboarding.review_document(document_id, "rejected", admin_id=admin_id, reason=payload.reason)
    return {"ok": True, "data": data}


@router.post("/drivers/{driver_id}/approve")
async def approve_driver(driver_id: str, admin: dict = Depends(require_admin)):
    data = await onboarding.approve_driver(driver_id)
    return {"ok": True, "data": data}


@router.post("/drivers/{driver_id}/reject")
async def reject_driver(driver_id: str, payload: RejectRequest, admin: dict = Depends(require_admin)):
    data = await onboarding.reject_driver(driver_id, payload.reason)
    return {"ok": True, "data": data}
