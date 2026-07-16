from fastapi import APIRouter, Depends, HTTPException
from typing import Optional
from app.core.auth import require_admin
from app.models.driver import DriverCreateRequest, AssignDriverRequest
from app.services.driver_service import DriverService
from app.services.booking_service import BookingService
from app.core.database import get_collection
from bson import ObjectId
from pydantic import BaseModel

class UpdateDriverRequest(BaseModel):
    is_active: Optional[bool] = None
    name: Optional[str] = None
    phone: Optional[str] = None

router = APIRouter()

@router.get("/drivers")
async def get_drivers(admin: dict = Depends(require_admin)):
    drivers = await DriverService.get_drivers()
    for d in drivers:
        d["_id"] = str(d["_id"])
        d.pop("hashed_password", None)
    return {"ok": True, "items": drivers, "total": len(drivers)}

@router.post("/drivers")
async def create_driver(payload: DriverCreateRequest, admin: dict = Depends(require_admin)):
    driver = await DriverService.create_driver(payload)
    return {"ok": True, "data": driver}

@router.patch("/drivers/{driver_id}")
async def update_driver(driver_id: str, payload: UpdateDriverRequest, admin: dict = Depends(require_admin)):
    try:
        obj_id = ObjectId(driver_id)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid driver ID")
        
    update_data = payload.model_dump(exclude_unset=True)
    if not update_data:
        return {"ok": True, "detail": "No fields to update"}
        
    col = get_collection("driver_users")
    if update_data.get("is_active") is True:
        existing = await col.find_one({"_id": obj_id})
        if not existing:
            raise HTTPException(status_code=404, detail="Driver not found")
        if not str(existing.get("photo_url") or existing.get("avatar_url") or "").strip():
            raise HTTPException(
                status_code=400,
                detail="Driver can only be approved after a photo has been uploaded from the app.",
            )
        update_data["status"] = "approved"
        update_data["verification_status"] = "approved"
        update_data["onboarding_status"] = "approved"
        if (existing.get("driver_type") or "with_unit") == "with_unit":
            update_data["vehicle.status"] = "approved"

    updated = await col.find_one_and_update(
        {"_id": obj_id},
        {"$set": update_data},
        return_document=True
    )
    
    if not updated:
        raise HTTPException(status_code=404, detail="Driver not found")
        
    updated["_id"] = str(updated["_id"])
    updated.pop("hashed_password", None)
    return {"ok": True, "data": updated}

@router.post("/bookings/{booking_id}/assign-driver")
async def assign_driver(booking_id: str, payload: AssignDriverRequest, admin: dict = Depends(require_admin)):
    updated_booking = await BookingService.admin_assign_driver(booking_id, payload)
    return {"ok": True, "data": updated_booking}
