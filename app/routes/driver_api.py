import json

from fastapi import APIRouter, Depends, Query, HTTPException, status, UploadFile, File
from typing import Optional
from pydantic import BaseModel, Field
from app.core.auth_driver import require_driver
from app.models.driver import (
    DriverLoginRequest, 
    RefreshTokenRequest,
    OnlineStatusUpdate, 
    BookingStatusUpdate, 
    DriverLocationUpdate,
    DriverJobCompleteRequest,
    DriverRideOtpVerifyRequest
)
from app.services.driver_service import DriverService
from app.services.booking_service import BookingService
from app.services.driver_itinerary_service import DriverItineraryService
from app.services.driver_assignment_service import (
    accept_job as accept_assigned_job,
    get_current_job_offer,
    poll_driver_job,
    reject_job as reject_assigned_job,
)

router = APIRouter()


def _print_driver_poll_response(driver_id: str, response: dict) -> None:
    try:
        print(
            "[DriverPoll] GET /api/driver/jobs/poll "
            f"driver_id={driver_id} response="
            f"{json.dumps(response, default=str, ensure_ascii=False)}",
            flush=True,
        )
    except Exception as exc:
        print(
            "[DriverPoll] GET /api/driver/jobs/poll "
            f"driver_id={driver_id} response_print_failed={exc}",
            flush=True,
        )


class DriverFcmTokenRequest(BaseModel):
    token: str = Field(..., min_length=10)
    platform: str = "unknown"
    device_id: Optional[str] = None


class DriverItineraryActionRequest(BaseModel):
    note: str = ""
    reason: str = ""
    lat: Optional[float] = None
    lng: Optional[float] = None


async def _enrich_job_detail_with_transport_stops(driver_id: str, booking_id: str, job: dict) -> dict:
    """Enrich job detail route response with canonical stops.

    This is intentionally applied at the route level so the public driver API contract
    exposes add-stop data even if service monkey-patches are not imported yet.
    """
    try:
        from bson import ObjectId
        from app.core.database import get_collection
        from app.services.transport_stops_service import enrich_transport_stops

        source_booking = await get_collection("bookings").find_one(
            {"_id": ObjectId(str(booking_id)), "driver_id": ObjectId(str(driver_id))}
        )
        if source_booking:
            return enrich_transport_stops(job, source_booking)
    except Exception:
        # Keep the existing job detail behavior if enrichment cannot be applied.
        return job
    return job


@router.post("/auth/login")
async def driver_login(payload: DriverLoginRequest):
    tokens = await DriverService.authenticate_driver(payload)
    return tokens


@router.post("/auth/refresh")
async def refresh_driver_token(payload: RefreshTokenRequest):
    from app.core.security import decode_refresh_token, create_access_token, create_refresh_token
    try:
        decoded_data = decode_refresh_token(payload.refresh_token)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(e))

    # Re-issue both tokens using the decoded data (excluding exp/type claims)
    token_data = {
        "sub": decoded_data.get("sub"),
        "role": decoded_data.get("role"),
        "driver_id": decoded_data.get("driver_id")
    }
    
    if not token_data["sub"] or not token_data["driver_id"]:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token payload.")
        
    access_token = create_access_token(token_data)
    refresh_token = create_refresh_token(token_data)
    
    return {
        "access_token": access_token,
        "refresh_token": refresh_token
    }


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


@router.post("/me/fcm-token")
async def register_fcm_token(payload: DriverFcmTokenRequest, driver: dict = Depends(require_driver)):
    driver_id = driver.get("driver_id")
    updated_profile = await DriverService.register_fcm_token(
        driver_id,
        payload.token,
        platform=payload.platform,
        device_id=payload.device_id,
    )
    return {"ok": True, "data": {"driver_id": updated_profile.get("_id"), "fcm_token_registered": True}}


@router.get("/dashboard")
async def get_dashboard(date: Optional[str] = Query(None), driver: dict = Depends(require_driver)):
    driver_id = driver.get("driver_id")
    dashboard = await BookingService.get_driver_dashboard(driver_id, date_filter=date)
    return {"ok": True, "data": dashboard}


@router.get("/earnings")
async def get_earnings(driver: dict = Depends(require_driver)):
    driver_id = driver.get("driver_id")
    earnings = await BookingService.get_driver_earnings(driver_id)
    return {"ok": True, "data": earnings}


@router.get("/jobs")
async def get_jobs(
    status: Optional[str] = Query(None),
    date: Optional[str] = Query("today"),
    driver: dict = Depends(require_driver)
):
    driver_id = driver.get("driver_id")
    return await BookingService.get_driver_jobs(driver_id, status_filter=status, date_filter=date)


@router.get("/job-offers/current")
async def get_current_offer(driver: dict = Depends(require_driver)):
    driver_id = driver.get("driver_id")
    offer = await get_current_job_offer(driver_id)
    return {"ok": True, "data": offer}


@router.get("/jobs/poll")
async def poll_jobs(driver: dict = Depends(require_driver)):
    driver_id = driver.get("driver_id")
    result = await poll_driver_job(driver_id)
    response = {"ok": True, "data": result}
    _print_driver_poll_response(driver_id, response)
    return response


@router.get("/jobs/{booking_id}")
async def get_job_detail(booking_id: str, driver: dict = Depends(require_driver)):
    driver_id = driver.get("driver_id")
    job = await BookingService.get_job_detail(driver_id, booking_id)
    job = await _enrich_job_detail_with_transport_stops(driver_id, booking_id, job)
    return {"ok": True, "data": job}


@router.get("/jobs/{booking_id}/itinerary")
async def get_job_itinerary(booking_id: str, driver: dict = Depends(require_driver)):
    driver_id = driver.get("driver_id")
    itinerary = await DriverItineraryService.get_itinerary(driver_id, booking_id)
    return {"ok": True, "data": itinerary}


@router.post("/jobs/{booking_id}/itinerary/{item_id}/arrived")
async def mark_itinerary_item_arrived(
    booking_id: str,
    item_id: str,
    payload: Optional[DriverItineraryActionRequest] = None,
    driver: dict = Depends(require_driver),
):
    driver_id = driver.get("driver_id")
    payload = payload or DriverItineraryActionRequest()
    itinerary = await DriverItineraryService.update_item_status(
        driver_id,
        booking_id,
        item_id,
        "arrived",
        note=payload.note,
        reason=payload.reason,
        lat=payload.lat,
        lng=payload.lng,
    )
    return {"ok": True, "data": itinerary}


@router.post("/jobs/{booking_id}/itinerary/{item_id}/complete")
async def mark_itinerary_item_complete(
    booking_id: str,
    item_id: str,
    payload: Optional[DriverItineraryActionRequest] = None,
    driver: dict = Depends(require_driver),
):
    driver_id = driver.get("driver_id")
    payload = payload or DriverItineraryActionRequest()
    itinerary = await DriverItineraryService.update_item_status(
        driver_id,
        booking_id,
        item_id,
        "completed",
        note=payload.note,
        reason=payload.reason,
        lat=payload.lat,
        lng=payload.lng,
    )
    return {"ok": True, "data": itinerary}


@router.post("/jobs/{booking_id}/itinerary/{item_id}/skip")
async def mark_itinerary_item_skipped(
    booking_id: str,
    item_id: str,
    payload: DriverItineraryActionRequest,
    driver: dict = Depends(require_driver),
):
    driver_id = driver.get("driver_id")
    itinerary = await DriverItineraryService.update_item_status(
        driver_id,
        booking_id,
        item_id,
        "skipped",
        note=payload.note,
        reason=payload.reason,
        lat=payload.lat,
        lng=payload.lng,
    )
    return {"ok": True, "data": itinerary}


@router.post("/jobs/{booking_id}/accept")
async def accept_job(booking_id: str, driver: dict = Depends(require_driver)):
    driver_id = driver.get("driver_id")
    result = await accept_assigned_job(driver_id, booking_id)
    if not result.get("ok"):
        raise HTTPException(status_code=409, detail=result.get("reason") or "Unable to accept job")
    updated_job = await BookingService.get_job_detail(driver_id, booking_id)
    updated_job = await _enrich_job_detail_with_transport_stops(driver_id, booking_id, updated_job)
    return {"ok": True, "data": updated_job}


@router.post("/jobs/{job_id}/complete")
async def complete_job(job_id: str, payload: DriverJobCompleteRequest, driver: dict = Depends(require_driver)):
    driver_id = driver.get("driver_id")
    return await BookingService.complete_driver_job(driver_id, job_id, payload)


@router.post("/jobs/{job_id}/ride-otp/verify")
async def verify_ride_otp(job_id: str, payload: DriverRideOtpVerifyRequest, driver: dict = Depends(require_driver)):
    driver_id = driver.get("driver_id")
    return await BookingService.verify_driver_ride_otp(driver_id, job_id, payload)


@router.post("/jobs/{booking_id}/status")
async def update_job_status(booking_id: str, payload: BookingStatusUpdate, driver: dict = Depends(require_driver)):
    driver_id = driver.get("driver_id")
    requested_status = str(payload.status or "").strip().lower()
    if requested_status in {"rejected", "reject", "declined", "decline"}:
        result = await reject_assigned_job(driver_id, booking_id, payload.note)
        if not result.get("ok"):
            raise HTTPException(status_code=409, detail=result.get("reason") or "Unable to reject job")
        return {"ok": True, "data": result}
    if requested_status == "accepted":
        result = await accept_assigned_job(driver_id, booking_id)
        if not result.get("ok"):
            raise HTTPException(status_code=409, detail=result.get("reason") or "Unable to accept job")
        updated_job = await BookingService.get_job_detail(driver_id, booking_id)
        updated_job = await _enrich_job_detail_with_transport_stops(driver_id, booking_id, updated_job)
        return {"ok": True, "data": updated_job}
    updated_job = await BookingService.update_job_status(driver_id, booking_id, payload)
    return {"ok": True, "data": updated_job}


@router.post("/location")
async def update_location(payload: DriverLocationUpdate, driver: dict = Depends(require_driver)):
    driver_id = driver.get("driver_id")
    result = await DriverService.update_location(driver_id, payload)
    return {"ok": True, "data": result}


@router.post("/me/avatar")
async def upload_driver_avatar(file: UploadFile = File(...), driver: dict = Depends(require_driver)):
    driver_id = driver.get("driver_id")
    try:
        from app.services.r2_storage_service import upload_file_to_r2
        from bson import ObjectId
        from datetime import datetime, timezone
        from app.core.database import get_collection

        upload_result = await upload_file_to_r2(
            file,
            prefix=f"drivers/{driver_id}/avatar",
            owner_slug="driver",
            image_type="avatar",
        )

        col = get_collection("driver_users")
        updated = await col.find_one_and_update(
            {"_id": ObjectId(driver_id)},
            {
                "$set": {
                    "avatar_url": upload_result.url,
                    "photo_url": upload_result.url,
                    "avatar_storage_key": upload_result.r2_key,
                    "updated_at": datetime.now(timezone.utc),
                }
            },
            return_document=True,
        )
        if not updated:
            raise HTTPException(status_code=404, detail="Driver profile not found")
        updated["_id"] = str(updated["_id"])
        updated.pop("hashed_password", None)
        return {"ok": True, "data": {"avatar_url": upload_result.url, "driver": updated}}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to upload avatar: {exc}") from exc
