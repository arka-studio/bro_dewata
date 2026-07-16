from typing import List, Optional, Dict, Any
from bson import ObjectId
from fastapi import HTTPException, status
from app.core.database import get_collection
from app.core.security import verify_password, hash_password, create_access_token, create_refresh_token
from app.models.driver import DriverUser, DriverLoginRequest, DriverCreateRequest, DriverLocationUpdate, DriverLocation
from datetime import datetime, timezone


class DriverService:
    @staticmethod
    async def initialize_indexes():
        drivers_col = get_collection("driver_users")
        await drivers_col.create_index("email", unique=True, sparse=True)
        await drivers_col.create_index("phone", unique=True, sparse=True)
        await drivers_col.create_index("is_active")
        await drivers_col.create_index("is_online")
        await drivers_col.create_index("fcm_tokens.token")
        await drivers_col.create_index("driver_type")
        await drivers_col.create_index("onboarding_status")
        await drivers_col.create_index("service_types")
        await drivers_col.create_index("vehicle.plate_number", unique=True, sparse=True)

        from app.services.driver_onboarding_service import initialize_driver_onboarding_indexes
        await initialize_driver_onboarding_indexes()
        
        locations_col = get_collection("driver_locations")
        await locations_col.create_index("driver_id")
        await locations_col.create_index("created_at")
        
        bookings_col = get_collection("bookings")
        await bookings_col.create_index("driver_id")
        await bookings_col.create_index("status")
        await bookings_col.create_index("booking_code", unique=True)
        await bookings_col.create_index("itinerary_status")
        
        logs_col = get_collection("booking_status_logs")
        await logs_col.create_index("booking_id")

        itinerary_logs_col = get_collection("booking_itinerary_logs")
        await itinerary_logs_col.create_index("booking_id")
        await itinerary_logs_col.create_index("driver_id")
        await itinerary_logs_col.create_index("item_id")
        await itinerary_logs_col.create_index("created_at")

    @staticmethod
    async def get_driver_by_id(driver_id: str) -> Optional[dict]:
        try:
            obj_id = ObjectId(driver_id)
        except Exception:
            return None
        return await get_collection("driver_users").find_one({"_id": obj_id})

    @staticmethod
    async def get_drivers(query: dict = {}) -> List[dict]:
        return await get_collection("driver_users").find(query).to_list(length=100)

    @staticmethod
    async def create_driver(payload: DriverCreateRequest) -> dict:
        col = get_collection("driver_users")
        # Check uniqueness
        if payload.email:
            existing_email = await col.find_one({"email": payload.email})
            if existing_email:
                raise HTTPException(status_code=400, detail="Email already registered")
        
        existing_phone = await col.find_one({"phone": payload.phone})
        if existing_phone:
            raise HTTPException(status_code=400, detail="Phone already registered")

        driver_doc = DriverUser(
            name=payload.name,
            email=payload.email,
            phone=payload.phone,
            hashed_password=hash_password(payload.password),
            vehicle=payload.vehicle
        )
        
        doc_dict = driver_doc.model_dump(by_alias=True, exclude_none=True)
        doc_dict.update({
            "status": "pending",
            "verification_status": "pending",
            "onboarding_status": "in_progress",
            "is_active": False,
            "is_online": False,
            "driver_type": "with_unit" if payload.vehicle else "driver_only",
        })
        result = await col.insert_one(doc_dict)
        doc_dict["_id"] = str(result.inserted_id)
        doc_dict.pop("hashed_password", None)
        return doc_dict

    @staticmethod
    async def authenticate_driver(payload: DriverLoginRequest) -> dict:
        col = get_collection("driver_users")
        raw_login = str(payload.email_or_phone or "").strip()
        lowered_login = raw_login.lower()
        try:
            from app.services.driver_onboarding_service import normalize_phone
            normalized_phone = normalize_phone(raw_login)
        except Exception:
            normalized_phone = raw_login

        query = {
            "$or": [
                {"email": lowered_login},
                {"email": raw_login},
                {"phone": normalized_phone},
                {"phone": raw_login},
            ]
        }
        driver = await col.find_one(query)
        
        if not driver:
            raise HTTPException(status_code=401, detail="Invalid credentials")
            
        if not verify_password(payload.password, driver["hashed_password"]):
            raise HTTPException(status_code=401, detail="Invalid credentials")
            
        driver_status = str(driver.get("status") or driver.get("verification_status") or "").lower()
        if driver_status in {"suspended", "rejected"}:
            raise HTTPException(status_code=403, detail="Account is deactivated")
        if driver_status != "pending" and not driver.get("is_active", True):
            raise HTTPException(status_code=403, detail="Account is deactivated")
            
        driver_id_str = str(driver["_id"])
        
        # Generate tokens
        token_data = {
            "sub": driver.get("email") or driver.get("phone"),
            "role": "driver",
            "driver_id": driver_id_str
        }
        access_token = create_access_token(token_data)
        refresh_token = create_refresh_token(token_data)
        
        return {
            "access_token": access_token,
            "refresh_token": refresh_token
        }

    @staticmethod
    async def update_online_status(driver_id: str, is_online: bool) -> dict:
        try:
            obj_id = ObjectId(driver_id)
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid driver id")
            
        col = get_collection("driver_users")
        existing = await col.find_one({"_id": obj_id})
        if not existing:
            raise HTTPException(status_code=404, detail="Driver not found")

        if is_online:
            driver_status = str(existing.get("status") or "").lower()
            verification_status = str(existing.get("verification_status") or "").lower()
            onboarding_status = str(existing.get("onboarding_status") or "").lower()
            if driver_status != "approved" or verification_status != "approved" or not existing.get("is_active"):
                raise HTTPException(status_code=403, detail="Driver account is not approved yet")
            # Legacy approved drivers may not have onboarding_status. New onboarding drivers must be approved.
            if onboarding_status and onboarding_status != "approved":
                raise HTTPException(status_code=403, detail="Driver onboarding is not approved yet")

        result = await col.find_one_and_update(
            {"_id": obj_id},
            {"$set": {"is_online": is_online, "updated_at": datetime.now(timezone.utc)}},
            return_document=True
        )
        
        if not result:
            raise HTTPException(status_code=404, detail="Driver not found")
            
        result["_id"] = str(result["_id"])
        result.pop("hashed_password", None)
        if is_online:
            from app.services.driver_assignment_service import dispatch_waiting_paid_bookings

            await dispatch_waiting_paid_bookings()
        return result

    @staticmethod
    async def register_fcm_token(driver_id: str, token: str, platform: str = "unknown", device_id: str | None = None) -> dict:
        try:
            obj_id = ObjectId(driver_id)
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid driver id")

        clean_token = str(token or "").strip()
        if not clean_token:
            raise HTTPException(status_code=422, detail="FCM token is required")

        now = datetime.now(timezone.utc)
        col = get_collection("driver_users")
        await col.update_one(
            {"_id": obj_id},
            {
                "$pull": {"fcm_tokens": {"token": clean_token}},
            },
        )
        result = await col.find_one_and_update(
            {"_id": obj_id},
            {
                "$push": {
                    "fcm_tokens": {
                        "token": clean_token,
                        "platform": str(platform or "unknown").strip() or "unknown",
                        "device_id": str(device_id or "").strip() or None,
                        "updated_at": now,
                    }
                },
                "$set": {
                    "fcm_token": clean_token,
                    "fcm_token_updated_at": now,
                    "updated_at": now,
                },
            },
            return_document=True,
        )
        if not result:
            raise HTTPException(status_code=404, detail="Driver not found")

        result["_id"] = str(result["_id"])
        result.pop("hashed_password", None)
        return result

    @staticmethod
    async def update_location(driver_id: str, payload: DriverLocationUpdate):
        try:
            driver_obj_id = ObjectId(driver_id)
            booking_obj_id = ObjectId(payload.booking_id) if payload.booking_id else None
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid ID format")

        location_doc = DriverLocation(
            driver_id=driver_obj_id,
            booking_id=booking_obj_id,
            lat=payload.lat,
            lng=payload.lng,
            heading=payload.heading,
            speed=payload.speed
        )
        
        locations_col = get_collection("driver_locations")
        await locations_col.insert_one(location_doc.model_dump(by_alias=True, exclude_none=True))
        
        # Update latest location on driver profile
        drivers_col = get_collection("driver_users")
        await drivers_col.update_one(
            {"_id": driver_obj_id},
            {"$set": {
                "latest_location": {
                    "lat": payload.lat,
                    "lng": payload.lng,
                    "heading": payload.heading,
                    "speed": payload.speed,
                    "updated_at": datetime.now(timezone.utc)
                }
            }}
        )
        return {"ok": True}
