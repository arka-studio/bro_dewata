from typing import List, Optional, Dict, Any
from bson import ObjectId
from fastapi import HTTPException, status
from app.core.database import get_collection
from app.models.driver import BookingStatusLog, BookingStatusUpdate, AssignDriverRequest
from datetime import datetime, timedelta, timezone
from urllib.parse import quote_plus
import logging

logger = logging.getLogger(__name__)
BALI_TZ = timezone(timedelta(hours=8))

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
        if isinstance(obj, datetime):
            return obj.isoformat()
        if isinstance(obj, dict):
            return {k: BookingService._to_str(v) for k, v in obj.items()}
        if isinstance(obj, list):
            return [BookingService._to_str(v) for v in obj]
        return obj

    @staticmethod
    def _first_present(*values: Any, default: Any = None) -> Any:
        for value in values:
            if value not in (None, ""):
                return value
        return default

    @staticmethod
    def _as_float(value: Any, default: float = 0.0) -> float:
        try:
            return float(value)
        except (TypeError, ValueError):
            return default

    @staticmethod
    def _dashboard_driver_payload(driver: dict) -> dict:
        return {
            "id": str(driver.get("_id") or ""),
            "name": driver.get("name") or "",
            "avatar_url": driver.get("avatar_url") or driver.get("photo_url") or "",
            "status": "online" if driver.get("is_online") else "offline",
            "rating": BookingService._as_float(driver.get("rating"), 0.0),
        }

    @staticmethod
    def _job_date(job: dict) -> str:
        request_details = job.get("request_details") or {}
        schedule = job.get("schedule") or {}
        pickup_datetime = BookingService._first_present(schedule.get("pickup_datetime"), request_details.get("pickup_datetime"))
        if isinstance(pickup_datetime, datetime):
            return pickup_datetime.astimezone(BALI_TZ).date().isoformat()
        return str(BookingService._first_present(request_details.get("date"), schedule.get("date"), default=""))

    @staticmethod
    def _pickup_time_iso(job: dict) -> str:
        request_details = job.get("request_details") or {}
        schedule = job.get("schedule") or {}
        pickup_datetime = BookingService._first_present(schedule.get("pickup_datetime"), request_details.get("pickup_datetime"))
        if isinstance(pickup_datetime, datetime):
            return pickup_datetime.astimezone(BALI_TZ).isoformat()

        date_value = str(BookingService._first_present(request_details.get("date"), schedule.get("date"), default="")).strip()
        time_value = str(BookingService._first_present(request_details.get("time"), schedule.get("time"), default="")).strip()
        if date_value and time_value:
            return f"{date_value}T{time_value}:00+08:00" if len(time_value) == 5 else f"{date_value}T{time_value}+08:00"
        return ""

    @staticmethod
    def _job_sort_value(job: dict) -> str:
        return BookingService._pickup_time_iso(job) or str((job.get("schedule") or {}).get("time") or "99:99")

    @staticmethod
    def _job_pricing(job: dict) -> dict:
        return job.get("pricing") or job.get("price") or {}

    @staticmethod
    def _job_currency(job: dict) -> str:
        return str(BookingService._first_present(BookingService._job_pricing(job).get("currency"), default="IDR"))

    @staticmethod
    def _job_amount(job: dict) -> float:
        pricing = BookingService._job_pricing(job)
        return BookingService._as_float(
            BookingService._first_present(
                pricing.get("final_total"),
                pricing.get("final_amount"),
                pricing.get("total_estimate"),
                pricing.get("estimated_total"),
                pricing.get("total"),
                pricing.get("amount"),
                default=0,
            )
        )

    @staticmethod
    def _distance_km(job: dict) -> float:
        route = job.get("route") or {}
        value = BookingService._first_present(route.get("distance_km"), route.get("estimated_distance_km"))
        if value not in (None, ""):
            return round(BookingService._as_float(value), 2)
        meters = BookingService._first_present(route.get("distance_meters"), route.get("distance"))
        if meters not in (None, ""):
            return round(BookingService._as_float(meters) / 1000, 2)
        distance_text = str(route.get("distance_text") or "")
        if distance_text.lower().endswith("km"):
            return round(BookingService._as_float(distance_text[:-2].strip()), 2)
        return 0.0

    @staticmethod
    def _map_preview_url(pickup: dict, destination: dict) -> str:
        pickup_lat = pickup.get("lat")
        pickup_lng = pickup.get("lng")
        destination_lat = destination.get("lat")
        destination_lng = destination.get("lng")
        if pickup_lat not in (None, "") and pickup_lng not in (None, "") and destination_lat not in (None, "") and destination_lng not in (None, ""):
            return (
                "https://www.google.com/maps/dir/?api=1"
                f"&origin={quote_plus(f'{pickup_lat},{pickup_lng}')}"
                f"&destination={quote_plus(f'{destination_lat},{destination_lng}')}"
                "&travelmode=driving"
            )
        pickup_label = pickup.get("name") or pickup.get("address")
        destination_label = destination.get("name") or destination.get("address")
        if pickup_label and destination_label:
            return (
                "https://www.google.com/maps/dir/?api=1"
                f"&origin={quote_plus(str(pickup_label))}"
                f"&destination={quote_plus(str(destination_label))}"
                "&travelmode=driving"
            )
        return ""

    @staticmethod
    def _dashboard_next_job_payload(job: dict) -> dict:
        request_details = job.get("request_details") or {}
        route = job.get("route") or {}
        pickup = route.get("pickup") or job.get("pickup") or {}
        destination = route.get("destination") or job.get("destination") or {}
        customer = job.get("customer") or {}

        return {
            "id": str(job.get("_id") or ""),
            "booking_id": str(job.get("_id") or ""),
            "booking_code": job.get("booking_code"),
            "type": BookingService._first_present(request_details.get("transfer_type"), job.get("type"), job.get("service_type"), default="pickup"),
            "pickup_time": BookingService._pickup_time_iso(job),
            "pickup_label": BookingService._first_present(pickup.get("name"), request_details.get("pickup_name"), default="Pickup"),
            "pickup_address": BookingService._first_present(pickup.get("address"), request_details.get("pickup_address"), default=""),
            "pickup_lat": BookingService._as_float(pickup.get("lat"), 0.0),
            "pickup_lng": BookingService._as_float(pickup.get("lng"), 0.0),
            "dropoff_label": BookingService._first_present(destination.get("name"), request_details.get("destination_name"), default="Destination"),
            "distance_km": BookingService._distance_km(job),
            "customer": {
                "name": BookingService._first_present(customer.get("name"), customer.get("full_name"), job.get("customer_name"), default=""),
                "rating": BookingService._first_present(customer.get("rating"), default=None),
            },
            "map_preview_url": BookingService._map_preview_url(pickup, destination),
        }

    @staticmethod
    def _is_pending_driver_offer(job: dict) -> bool:
        assignment = job.get("assignment") or {}
        return job.get("status") == "assigned" and assignment.get("status") == "offered"

    @staticmethod
    def _driver_job_payload(job: dict) -> dict:
        if not BookingService._is_pending_driver_offer(job):
            full_job = BookingService._to_str(job)
            full_job["has_full_details"] = True
            return full_job

        from app.services.driver_assignment_service import build_job_preview

        preview = build_job_preview(job)
        return {
            "_id": str(job.get("_id")),
            "booking_code": job.get("booking_code"),
            "status": job.get("status"),
            "assignment_status": (job.get("assignment") or {}).get("status"),
            "has_full_details": False,
            "job_preview": preview,
        }

    @staticmethod
    async def get_driver_dashboard(driver_id: str, date_filter: str | None = None) -> dict:
        try:
            driver_obj_id = ObjectId(driver_id)
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid driver id")
            
        driver_col = get_collection("driver_users")
        driver = await driver_col.find_one({"_id": driver_obj_id})
        if not driver:
            raise HTTPException(status_code=404, detail="Driver not found")
            
        dashboard_date = (date_filter or datetime.now(BALI_TZ).date().isoformat()).strip()
        bookings_col = get_collection("bookings")

        today_jobs_cursor = bookings_col.find({
            "driver_id": driver_obj_id,
            "status": {"$ne": "cancelled"},
            "$or": [
                {"schedule.date": dashboard_date},
                {"request_details.date": dashboard_date},
            ],
        })
        today_jobs = await today_jobs_cursor.to_list(length=100)

        completed_jobs = [j for j in today_jobs if j.get("status") == "completed"]
        currency = next((BookingService._job_currency(j) for j in today_jobs if BookingService._job_currency(j)), "IDR")

        next_job = None
        pending_jobs = [j for j in today_jobs if j.get("status") not in ["completed", "cancelled"]]
        if pending_jobs:
            pending_jobs.sort(key=BookingService._job_sort_value)
            next_job = BookingService._dashboard_next_job_payload(pending_jobs[0])

        summary = {
            "date": dashboard_date,
            "jobs_done": len(completed_jobs),
            "earnings": sum(BookingService._job_amount(j) for j in completed_jobs),
            "currency": currency,
        }

        return {
            "driver": BookingService._dashboard_driver_payload(driver),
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
        return [BookingService._driver_job_payload(job) for job in jobs]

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
            
        return BookingService._driver_job_payload(job)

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
