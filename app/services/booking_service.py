from typing import List, Optional, Dict, Any
from bson import ObjectId
from fastapi import HTTPException, status
from app.core.database import get_collection
from app.models.driver import BookingStatusLog, BookingStatusUpdate, AssignDriverRequest, DriverJobCompleteRequest, DriverRideOtpVerifyRequest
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

    JOB_SCREEN_STATUSES = {
        "accepted": "confirmed",
        "assigned": "confirmed",
        "confirmed": "confirmed",
        "on_the_way": "confirmed",
        "arrived": "confirmed",
        "trip_started": "on_trip",
        "on_trip": "on_trip",
        "completed": "completed",
        "cancelled": "cancelled",
    }
    JOB_SCREEN_LABELS = {
        "confirmed": "Confirmed",
        "on_trip": "On Trip",
        "completed": "Completed",
        "cancelled": "Cancelled",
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
    def _as_int(value: Any, default: int = 0) -> int:
        try:
            return int(value)
        except (TypeError, ValueError):
            return default

    @staticmethod
    def _ensure_bali_datetime(value: Any) -> datetime | None:
        if isinstance(value, datetime):
            if value.tzinfo is None:
                value = value.replace(tzinfo=timezone.utc)
            return value.astimezone(BALI_TZ)
        if isinstance(value, str) and value.strip():
            try:
                parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=BALI_TZ)
                return parsed.astimezone(BALI_TZ)
            except ValueError:
                return None
        return None

    @staticmethod
    def _selected_date(date_filter: str | None) -> str:
        value = str(date_filter or "today").strip().lower()
        if not value or value == "today":
            return datetime.now(BALI_TZ).date().isoformat()
        return value

    @staticmethod
    def _display_date(date_value: str) -> str:
        try:
            dt = datetime.strptime(date_value, "%Y-%m-%d")
        except ValueError:
            return date_value
        try:
            return dt.strftime("%A, %b %-d")
        except Exception:
            return dt.strftime("%A, %b %#d")

    @staticmethod
    def _screen_status(status: str | None) -> str:
        return BookingService.JOB_SCREEN_STATUSES.get(str(status or "").strip().lower(), "confirmed")

    @staticmethod
    def _driver_header(driver: dict) -> dict:
        return {
            "id": str(driver.get("_id") or ""),
            "name": driver.get("name") or "",
            "avatar_url": driver.get("avatar_url") or driver.get("photo_url") or None,
            "status": "online" if driver.get("is_online") else "offline",
        }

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
    def _scheduled_datetime(job: dict) -> datetime | None:
        request_details = job.get("request_details") or {}
        schedule = job.get("schedule") or {}
        pickup_datetime = BookingService._first_present(
            job.get("scheduled_time"),
            schedule.get("pickup_datetime"),
            request_details.get("pickup_datetime"),
        )
        parsed = BookingService._ensure_bali_datetime(pickup_datetime)
        if parsed:
            return parsed

        date_value = str(BookingService._first_present(request_details.get("date"), schedule.get("date"), default="")).strip()
        time_value = str(BookingService._first_present(request_details.get("time"), schedule.get("time"), default="")).strip()
        if not date_value:
            return None
        if not time_value:
            time_value = "00:00"
        try:
            time_part = time_value if len(time_value) > 5 else f"{time_value}:00"
            return datetime.fromisoformat(f"{date_value}T{time_part}+08:00").astimezone(BALI_TZ)
        except ValueError:
            return None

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
        from app.core.config import settings
        api_key = settings.GOOGLE_MAPS_API_KEY
        if not api_key:
            return ""

        pickup_lat = pickup.get("lat")
        pickup_lng = pickup.get("lng")
        destination_lat = destination.get("lat")
        destination_lng = destination.get("lng")
        
        markers = []
        if pickup_lat not in (None, "") and pickup_lng not in (None, ""):
            markers.append(f"markers=color:0x00B14F|label:P|{pickup_lat},{pickup_lng}")
        else:
            pickup_label = pickup.get("name") or pickup.get("address")
            if pickup_label:
                markers.append(f"markers=color:0x00B14F|label:P|{quote_plus(str(pickup_label))}")
                
        if destination_lat not in (None, "") and destination_lng not in (None, ""):
            markers.append(f"markers=color:0x191C1D|label:D|{destination_lat},{destination_lng}")
        else:
            destination_label = destination.get("name") or destination.get("address")
            if destination_label:
                markers.append(f"markers=color:0x191C1D|label:D|{quote_plus(str(destination_label))}")
                
        if markers:
            markers_str = "&".join(markers)
            return f"https://maps.googleapis.com/maps/api/staticmap?size=400x150&scale=2&{markers_str}&key={api_key}"
            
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
            "status": job.get("status"),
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
    def _point_payload(point: dict, fallback_label: str = "") -> dict:
        return {
            "label": BookingService._first_present(point.get("label"), point.get("name"), fallback_label, default=""),
            "address": point.get("address") or "",
            "lat": BookingService._as_float(point.get("lat"), 0.0),
            "lng": BookingService._as_float(point.get("lng"), 0.0),
        }

    @staticmethod
    def _passenger_count(job: dict) -> int:
        request_details = job.get("request_details") or {}
        passengers = job.get("passengers") or {}
        explicit = BookingService._first_present(job.get("passenger_count"), request_details.get("passenger_count"))
        if explicit not in (None, ""):
            return BookingService._as_int(explicit, 1)
        adults = BookingService._as_int(BookingService._first_present(request_details.get("adults"), passengers.get("adults"), default=1), 1)
        children = BookingService._as_int(BookingService._first_present(request_details.get("children"), passengers.get("children"), default=0), 0)
        return max(1, adults + children)

    @staticmethod
    def _vehicle_type(job: dict) -> str:
        selected_vehicle = job.get("selected_vehicle") or {}
        vehicle = job.get("vehicle") or {}
        return BookingService._first_present(
            job.get("vehicle_type"),
            selected_vehicle.get("label"),
            selected_vehicle.get("name"),
            vehicle.get("type"),
            default="Private Vehicle",
        )

    @staticmethod
    def _driver_job_screen_payload(job: dict) -> dict:
        request_details = job.get("request_details") or {}
        route = job.get("route") or {}
        pickup = route.get("pickup") or job.get("pickup") or {}
        dropoff = route.get("destination") or route.get("dropoff") or job.get("destination") or job.get("dropoff") or {}
        customer = job.get("customer") or {}
        status = BookingService._screen_status(job.get("status"))
        scheduled_dt = BookingService._scheduled_datetime(job)
        now = datetime.now(BALI_TZ)
        starts_in_minutes = None
        starts_in_label = None
        if scheduled_dt and status == "confirmed":
            starts_in_minutes = max(0, int((scheduled_dt - now).total_seconds() // 60))
            starts_in_label = f"Starts in {starts_in_minutes}m"
        pickup_payload = BookingService._point_payload(
            pickup,
            BookingService._first_present(request_details.get("pickup_name"), default="Pickup"),
        )
        dropoff_payload = BookingService._point_payload(
            dropoff,
            BookingService._first_present(request_details.get("destination_name"), default="Drop-off"),
        )

        payload = {
            "id": str(job.get("_id") or ""),
            "booking_id": str(job.get("_id") or job.get("booking_id") or ""),
            "status": status,
            "status_label": BookingService.JOB_SCREEN_LABELS.get(status, "Confirmed"),
            "scheduled_time": scheduled_dt.isoformat() if scheduled_dt else "",
            "display_time": scheduled_dt.strftime("%I:%M %p") if scheduled_dt else "",
            "passenger": {
                "name": BookingService._first_present(customer.get("name"), customer.get("full_name"), job.get("customer_name"), default=""),
                "phone": BookingService._first_present(customer.get("phone"), customer.get("whatsapp"), job.get("customer_phone"), default=""),
                "passenger_count": BookingService._passenger_count(job),
            },
            "vehicle_type": BookingService._vehicle_type(job),
            "pickup": pickup_payload,
            "dropoff": dropoff_payload,
            "route_summary": f"{pickup_payload['label']} to {dropoff_payload['label']}",
            "can_start": status == "confirmed",
            "can_complete": status == "on_trip",
        }
        if starts_in_minutes is not None:
            payload["starts_in_minutes"] = starts_in_minutes
            payload["starts_in_label"] = starts_in_label
        return payload

    @staticmethod
    def _job_screen_sort_key(job_payload: dict) -> tuple:
        status = job_payload.get("status")
        scheduled = job_payload.get("scheduled_time") or ""
        group = 1
        if status in {"confirmed", "on_trip"}:
            group = 0
        elif status == "completed":
            group = 2
        elif status == "cancelled":
            group = 3
        return (group, scheduled)

    @staticmethod
    def _is_pending_driver_offer(job: dict) -> bool:
        assignment = job.get("assignment") or {}
        return job.get("status") == "assigned" and assignment.get("status") == "offered"

    @staticmethod
    def _driver_job_payload(job: dict) -> dict:
        if not BookingService._is_pending_driver_offer(job):
            full_job = BookingService._to_str(job)
            full_job["has_full_details"] = True
            route = job.get("route") or {}
            pickup = route.get("pickup") or job.get("pickup") or {}
            destination = route.get("destination") or job.get("destination") or {}
            full_job["map_preview_url"] = BookingService._map_preview_url(pickup, destination)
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
            
        # Expire stale job offers so they don't show up on dashboard
        from app.services.driver_assignment_service import expire_stale_offers
        try:
            await expire_stale_offers()
        except Exception as e:
            logger.error(f"Error expiring stale offers on dashboard: {e}")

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
        # Query bookings for any pending/active status today or in the future
        next_job_cursor = bookings_col.find({
            "driver_id": driver_obj_id,
            "status": {"$in": ["assigned", "accepted", "confirmed", "on_the_way", "arrived", "trip_started", "on_trip"]},
        })
        all_pending_jobs = await next_job_cursor.to_list(length=100)
        if all_pending_jobs:
            all_pending_jobs.sort(key=BookingService._job_sort_value)
            future_or_today_pending = [
                j for j in all_pending_jobs 
                if BookingService._job_date(j) >= dashboard_date
            ]
            if future_or_today_pending:
                next_job = BookingService._dashboard_next_job_payload(future_or_today_pending[0])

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
    async def get_driver_earnings(driver_id: str) -> dict:
        """Return today's and the current week's completed-job earnings in Bali time."""
        try:
            driver_obj_id = ObjectId(driver_id)
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid driver id")

        driver = await get_collection("driver_users").find_one({"_id": driver_obj_id}, {"_id": 1})
        if not driver:
            raise HTTPException(status_code=404, detail="Driver not found")

        now_bali = datetime.now(BALI_TZ)
        today = now_bali.date()
        week_start_date = today - timedelta(days=today.weekday())
        day_start_bali = datetime.combine(today, datetime.min.time(), tzinfo=BALI_TZ)
        day_end_bali = day_start_bali + timedelta(days=1)
        week_start_bali = datetime.combine(week_start_date, datetime.min.time(), tzinfo=BALI_TZ)
        week_end_bali = week_start_bali + timedelta(days=7)

        completed_jobs = await get_collection("bookings").find({
            "driver_id": driver_obj_id,
            "status": "completed",
            "completed_at": {
                "$gte": week_start_bali.astimezone(timezone.utc),
                "$lt": week_end_bali.astimezone(timezone.utc),
            },
        }).to_list(length=1000)

        daily_jobs = []
        for job in completed_jobs:
            completed_at = BookingService._ensure_bali_datetime(job.get("completed_at"))
            if completed_at and day_start_bali <= completed_at < day_end_bali:
                daily_jobs.append(job)

        currency = next(
            (BookingService._job_currency(job) for job in completed_jobs if BookingService._job_currency(job)),
            "IDR",
        )
        return {
            "timezone": "Asia/Makassar",
            "currency": currency,
            "daily": {
                "date": today.isoformat(),
                "completed_jobs": len(daily_jobs),
                "amount": sum(BookingService._job_amount(job) for job in daily_jobs),
            },
            "weekly": {
                "start_date": week_start_date.isoformat(),
                "end_date": (week_start_date + timedelta(days=6)).isoformat(),
                "completed_jobs": len(completed_jobs),
                "amount": sum(BookingService._job_amount(job) for job in completed_jobs),
            },
        }

    @staticmethod
    async def get_driver_jobs(driver_id: str, status_filter: str = None, date_filter: str = None) -> dict:
        try:
            driver_obj_id = ObjectId(driver_id)
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid driver id")

        selected_date = BookingService._selected_date(date_filter)
        driver = await get_collection("driver_users").find_one({"_id": driver_obj_id})
        if not driver:
            raise HTTPException(status_code=404, detail="Driver not found")

        query = {
            "driver_id": driver_obj_id,
            "$or": [
                {"schedule.date": selected_date},
                {"request_details.date": selected_date},
            ],
        }

        if status_filter:
            if status_filter == "new":
                query["status"] = "assigned"
            elif status_filter == "active":
                query["status"] = {"$in": ["accepted", "confirmed", "on_the_way", "arrived", "trip_started", "on_trip"]}
            elif status_filter != "all":
                query["status"] = status_filter

        bookings_col = get_collection("bookings")
        jobs = await bookings_col.find(query).to_list(length=100)
        items = [BookingService._driver_job_screen_payload(job) for job in jobs]
        items.sort(key=BookingService._job_screen_sort_key)
        return {
            "success": True,
            "date": selected_date,
            "display_date": BookingService._display_date(selected_date),
            "total_assignments": len(items),
            "driver": BookingService._driver_header(driver),
            "jobs": items,
        }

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
    async def complete_driver_job(driver_id: str, job_id: str, payload: DriverJobCompleteRequest) -> dict:
        try:
            driver_obj_id = ObjectId(driver_id)
            job_obj_id = ObjectId(job_id)
        except Exception:
            raise HTTPException(status_code=404, detail="Job not found")

        bookings_col = get_collection("bookings")
        job = await bookings_col.find_one({"_id": job_obj_id})
        if not job:
            raise HTTPException(status_code=404, detail="Job not found")
        if job.get("driver_id") != driver_obj_id:
            raise HTTPException(status_code=403, detail="Job does not belong to authenticated driver")

        status_value = str(job.get("status") or "").strip().lower()
        if status_value not in {"on_trip", "trip_started"}:
            raise HTTPException(status_code=400, detail="Job status must be on_trip")

        now = datetime.now(timezone.utc)
        updated_job = await bookings_col.find_one_and_update(
            {"_id": job_obj_id, "driver_id": driver_obj_id},
            {
                "$set": {
                    "status": "completed",
                    "completed_at": now,
                    "complete_location": {
                        "lat": payload.lat,
                        "lng": payload.lng,
                    },
                    "complete_note": payload.note or "",
                    "updated_at": now,
                }
            },
            return_document=True,
        )

        logs_col = get_collection("booking_status_logs")
        log_entry = BookingStatusLog(
            booking_id=job_obj_id,
            driver_id=driver_obj_id,
            status="completed",
            note=payload.note or "Passenger dropped off",
        )
        await logs_col.insert_one(log_entry.model_dump(by_alias=True, exclude_none=True))

        completed_at = BookingService._ensure_bali_datetime(updated_job.get("completed_at") if updated_job else now)
        return {
            "success": True,
            "job": {
                "id": str(job_obj_id),
                "status": "completed",
                "status_label": "Completed",
                "completed_at": completed_at.isoformat() if completed_at else now.isoformat(),
            },
        }

    @staticmethod
    async def verify_driver_ride_otp(driver_id: str, job_id: str, payload: DriverRideOtpVerifyRequest) -> dict:
        try:
            driver_obj_id = ObjectId(driver_id)
            job_obj_id = ObjectId(job_id)
        except Exception:
            raise HTTPException(status_code=404, detail="Job not found")

        bookings_col = get_collection("bookings")
        job = await bookings_col.find_one({"_id": job_obj_id})
        if not job:
            raise HTTPException(status_code=404, detail="Job not found")
        if job.get("driver_id") != driver_obj_id:
            raise HTTPException(status_code=403, detail="Job does not belong to authenticated driver")

        status_value = str(job.get("status") or "").strip().lower()
        if status_value in {"completed", "cancelled"}:
            raise HTTPException(status_code=400, detail="Job cannot be started from current status")

        ride_otp = job.get("ride_otp") or {}
        expected_code = str(ride_otp.get("code") or "").strip()
        if not expected_code or ride_otp.get("status") != "active":
            raise HTTPException(status_code=400, detail="Ride OTP is not active")

        submitted_code = str(payload.otp or "").strip()
        now = datetime.now(timezone.utc)
        if submitted_code != expected_code:
            await bookings_col.update_one(
                {"_id": job_obj_id},
                {
                    "$inc": {"ride_otp.attempts": 1},
                    "$set": {"ride_otp.last_attempt_at": now, "updated_at": now},
                },
            )
            raise HTTPException(status_code=400, detail="Invalid Ride OTP")

        set_values: dict[str, Any] = {
            "status": "on_trip",
            "started_at": now,
            "ride_otp.status": "verified",
            "ride_otp.verified_at": now,
            "ride_otp.verified_by_driver_id": driver_obj_id,
            "updated_at": now,
        }
        if payload.lat is not None and payload.lng is not None:
            set_values["start_location"] = {"lat": payload.lat, "lng": payload.lng}

        await bookings_col.update_one({"_id": job_obj_id, "driver_id": driver_obj_id}, {"$set": set_values})

        logs_col = get_collection("booking_status_logs")
        log_entry = BookingStatusLog(
            booking_id=job_obj_id,
            driver_id=driver_obj_id,
            status="on_trip",
            note="Ride OTP verified",
        )
        await logs_col.insert_one(log_entry.model_dump(by_alias=True, exclude_none=True))

        started_at = BookingService._ensure_bali_datetime(now)
        return {
            "success": True,
            "job": {
                "id": str(job_obj_id),
                "status": "on_trip",
                "status_label": "On Trip",
                "started_at": started_at.isoformat() if started_at else now.isoformat(),
            },
        }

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
