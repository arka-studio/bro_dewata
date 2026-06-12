from typing import List, Optional, Dict, Any
from bson import ObjectId
from fastapi import HTTPException, status
from app.core.database import get_collection
from app.models.driver import BookingStatusLog, BookingStatusUpdate, AssignDriverRequest
from datetime import datetime, timezone
import logging

logger = logging.getLogger(__name__)

class BookingService:
    ALLOWED_TRANSITIONS = {
        "assigned": ["accepted", "cancelled"],
        "accepted": ["on_the_way", "cancelled"],
        "on_the_way": ["arrived", "cancelled"],
        "arrived": ["trip_started", "cancelled"],
        "trip_started": ["completed"],
        "completed": [],
        "cancelled": []
    }

    @staticmethod
    def _to_str(obj: Any) -> Any:
        if isinstance(obj, ObjectId):
            return str(obj)
        if isinstance(obj, dict):
            return {k: BookingService._to_str(v) for k, v in obj.items()}
        if isinstance(obj, list):
            return [BookingService._to_str(v) for v in obj]
        return obj

    @staticmethod
    async def get_driver_dashboard(driver_id: str) -> dict:
        try:
            driver_obj_id = ObjectId(driver_id)
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid driver id")
            
        driver_col = get_collection("driver_users")
        driver = await driver_col.find_one({"_id": driver_obj_id})
        if not driver:
            raise HTTPException(status_code=404, detail="Driver not found")
            
        driver = BookingService._to_str(driver)
        driver.pop("hashed_password", None)

        # Calculate today's summary
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        bookings_col = get_collection("bookings")
        
        # Today's jobs
        today_jobs_cursor = bookings_col.find({
            "driver_id": driver_obj_id,
            "schedule.date": today,
            "status": {"$ne": "cancelled"}
        })
        today_jobs = await today_jobs_cursor.to_list(length=100)
        
        completed_count = sum(1 for j in today_jobs if j.get("status") == "completed")
        active_count = sum(1 for j in today_jobs if j.get("status") in ["accepted", "on_the_way", "arrived", "trip_started"])
        
        # Next job (earliest pending/assigned/active job today)
        next_job = None
        pending_jobs = [j for j in today_jobs if j.get("status") not in ["completed", "cancelled"]]
        if pending_jobs:
            # Sort by time string or pickup_datetime
            pending_jobs.sort(key=lambda x: x.get("schedule", {}).get("time", "99:99"))
            next_job = BookingService._to_str(pending_jobs[0])
            
        summary = {
            "today_jobs": len(today_jobs),
            "completed": completed_count,
            "active_jobs": active_count,
            "estimated_earnings": sum(j.get("price", {}).get("estimated_total", 0) for j in today_jobs if j.get("status") == "completed")
        }

        return {
            "driver": driver,
            "summary": summary,
            "next_job": next_job
        }

    @staticmethod
    async def get_driver_jobs(driver_id: str, status_filter: str = None, date_filter: str = None) -> List[dict]:
        try:
            driver_obj_id = ObjectId(driver_id)
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid driver id")
            
        query = {"driver_id": driver_obj_id}
        
        if date_filter:
            query["schedule.date"] = date_filter
            
        if status_filter:
            if status_filter == "new":
                query["status"] = "assigned"
            elif status_filter == "active":
                query["status"] = {"$in": ["accepted", "on_the_way", "arrived", "trip_started"]}
            elif status_filter != "all":
                query["status"] = status_filter
                
        bookings_col = get_collection("bookings")
        jobs = await bookings_col.find(query).sort("schedule.pickup_datetime", 1).to_list(length=100)
        return BookingService._to_str(jobs)

    @staticmethod
    async def get_job_detail(driver_id: str, booking_id: str) -> dict:
        try:
            driver_obj_id = ObjectId(driver_id)
            booking_obj_id = ObjectId(booking_id)
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid IDs")
            
        bookings_col = get_collection("bookings")
        job = await bookings_col.find_one({"_id": booking_obj_id, "driver_id": driver_obj_id})
        
        if not job:
            raise HTTPException(status_code=404, detail="Booking not found or not assigned to you")
            
        return BookingService._to_str(job)

    @staticmethod
    async def update_job_status(driver_id: str, booking_id: str, payload: BookingStatusUpdate) -> dict:
        try:
            driver_obj_id = ObjectId(driver_id)
            booking_obj_id = ObjectId(booking_id)
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid IDs")
            
        bookings_col = get_collection("bookings")
        job = await bookings_col.find_one({"_id": booking_obj_id, "driver_id": driver_obj_id})
        
        if not job:
            raise HTTPException(status_code=404, detail="Booking not found or not assigned to you")
            
        current_status = job.get("status", "pending")
        new_status = payload.status
        
        # Validate transition
        allowed_next = BookingService.ALLOWED_TRANSITIONS.get(current_status, [])
        if new_status not in allowed_next:
            raise HTTPException(
                status_code=400, 
                detail=f"Invalid status transition from '{current_status}' to '{new_status}'"
            )
            
        if new_status == "cancelled" and not payload.note:
            raise HTTPException(status_code=400, detail="Reason required for cancellation")

        # Update booking
        now = datetime.now(timezone.utc)
        update_doc = {"status": new_status, "updated_at": now}
        
        # Update
        updated_job = await bookings_col.find_one_and_update(
            {"_id": booking_obj_id},
            {"$set": update_doc},
            return_document=True
        )
        
        # Log status change
        logs_col = get_collection("booking_status_logs")
        log_entry = BookingStatusLog(
            booking_id=booking_obj_id,
            driver_id=driver_obj_id,
            status=new_status,
            note=payload.note
        )
        await logs_col.insert_one(log_entry.model_dump(by_alias=True, exclude_none=True))
        
        return BookingService._to_str(updated_job)

    @staticmethod
    async def get_job_summary(driver_id: str, booking_id: str) -> dict:
        job = await BookingService.get_job_detail(driver_id, booking_id)
        if job.get("status") != "completed":
            raise HTTPException(status_code=400, detail="Job is not completed yet")
            
        return {
            "booking_code": job.get("booking_code"),
            "status": job.get("status"),
            "pickup": job.get("pickup", {}).get("name"),
            "destination": job.get("destination", {}).get("name"),
            "completed_at": job.get("updated_at"),
            "price": job.get("price"),
            "customer": job.get("customer")
        }

    # --- ADMIN API ---
    @staticmethod
    async def admin_assign_driver(booking_id: str, payload: AssignDriverRequest) -> dict:
        try:
            booking_obj_id = ObjectId(booking_id)
            driver_obj_id = ObjectId(payload.driver_id)
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid IDs")
            
        driver_col = get_collection("driver_users")
        driver = await driver_col.find_one({"_id": driver_obj_id})
        if not driver:
            raise HTTPException(status_code=404, detail="Driver not found")
            
        bookings_col = get_collection("bookings")
        booking = await bookings_col.find_one({"_id": booking_obj_id})
        if not booking:
            raise HTTPException(status_code=404, detail="Booking not found")
            
        now = datetime.now(timezone.utc)
        
        driver_snapshot = {
            "name": driver.get("name"),
            "phone": driver.get("phone"),
            "vehicle": driver.get("vehicle", {})
        }
        
        updated_booking = await bookings_col.find_one_and_update(
            {"_id": booking_obj_id},
            {"$set": {
                "status": "assigned",
                "driver_id": driver_obj_id,
                "driver_snapshot": driver_snapshot,
                "updated_at": now
            }},
            return_document=True
        )
        
        logs_col = get_collection("booking_status_logs")
        log_entry = BookingStatusLog(
            booking_id=booking_obj_id,
            status="assigned",
            note=f"Assigned to driver {driver_snapshot['name']} by admin"
        )
        await logs_col.insert_one(log_entry.model_dump(by_alias=True, exclude_none=True))
        
        return BookingService._to_str(updated_booking)
