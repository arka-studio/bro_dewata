from fastapi import APIRouter, Depends, Query, HTTPException, status
from typing import Optional
from app.core.auth_driver import require_driver
from app.models.driver import (
    DriverLoginRequest, 
    OnlineStatusUpdate, 
    BookingStatusUpdate, 
    DriverLocationUpdate
)
from app.services.driver_service import DriverService
from app.services.booking_service import BookingService

router = APIRouter()

@router.post("/auth/login")
async def driver_login(payload: DriverLoginRequest):
    result = await DriverService.authenticate_driver(payload)
    return {"ok": True, "data": result.model_dump(by_alias=True, exclude_none=True)}

@router.get("/me")
async def get_my_profile(driver: dict = Depends(require_driver)):
    driver_id = driver.get("driver_id")
    profile = await DriverService.get_driver_by_id(driver_id)
    if not profile:
        raise HTTPException(status_code=404, detail="Driver profile not found")
    profile["_id"] = str(profile["_id"])
    profile.pop("hashed_password", None)
    return {"ok": True, "data": profile}

@router.patch("/me/online-status")
async def update_online_status(payload: OnlineStatusUpdate, driver: dict = Depends(require_driver)):
    driver_id = driver.get("driver_id")
    updated_profile = await DriverService.update_online_status(driver_id, payload.is_online)
    return {"ok": True, "data": updated_profile}

@router.get("/dashboard")
async def get_dashboard(driver: dict = Depends(require_driver)):
    driver_id = driver.get("driver_id")
    dashboard = await BookingService.get_driver_dashboard(driver_id)
    return {"ok": True, "data": dashboard}

@router.get("/jobs")
async def get_jobs(
    status: Optional[str] = Query(None),
    date: Optional[str] = Query(None),
    driver: dict = Depends(require_driver)
):
    driver_id = driver.get("driver_id")
    jobs = await BookingService.get_driver_jobs(driver_id, status_filter=status, date_filter=date)
    return {"ok": True, "items": jobs, "total": len(jobs)}

@router.get("/jobs/{booking_id}")
async def get_job_detail(booking_id: str, driver: dict = Depends(require_driver)):
    driver_id = driver.get("driver_id")
    job = await BookingService.get_job_detail(driver_id, booking_id)
    return {"ok": True, "data": job}

@router.post("/jobs/{booking_id}/accept")
async def accept_job(booking_id: str, driver: dict = Depends(require_driver)):
    driver_id = driver.get("driver_id")
    payload = BookingStatusUpdate(status="accepted", note="Driver accepted job")
    updated_job = await BookingService.update_job_status(driver_id, booking_id, payload)
    return {"ok": True, "data": updated_job}

@router.post("/jobs/{booking_id}/status")
async def update_job_status(booking_id: str, payload: BookingStatusUpdate, driver: dict = Depends(require_driver)):
    driver_id = driver.get("driver_id")
    updated_job = await BookingService.update_job_status(driver_id, booking_id, payload)
    return {"ok": True, "data": updated_job}

@router.post("/location")
async def update_location(payload: DriverLocationUpdate, driver: dict = Depends(require_driver)):
    driver_id = driver.get("driver_id")
    result = await DriverService.update_location(driver_id, payload)
    return {"ok": True, "data": result}

@router.get("/jobs/{booking_id}/summary")
async def get_job_summary(booking_id: str, driver: dict = Depends(require_driver)):
    driver_id = driver.get("driver_id")
    summary = await BookingService.get_job_summary(driver_id, booking_id)
    return {"ok": True, "data": summary}
