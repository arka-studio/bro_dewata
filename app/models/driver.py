from datetime import datetime, timezone
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field

from app.models.base import MongoBaseModel, PyObjectId


# -----------------------------------------------------------------------------
# Sub-models
# -----------------------------------------------------------------------------

class VehicleInfo(BaseModel):
    type: str = "MPV"
    brand: str = ""
    model: str = ""
    plate_number: str = ""
    color: str = ""
    max_pax: int = 4
    max_luggage: int = 2


class CustomerInfo(BaseModel):
    name: str = ""
    phone: str = ""
    email: str = ""


class DriverSnapshot(BaseModel):
    name: str = ""
    phone: str = ""
    vehicle: VehicleInfo = Field(default_factory=VehicleInfo)


class LocationPoint(BaseModel):
    name: str = ""
    address: str = ""
    lat: float = 0.0
    lng: float = 0.0
    place_id: str = ""


class ScheduleInfo(BaseModel):
    date: str = ""
    time: str = ""
    pickup_datetime: Optional[datetime] = None


class PassengersInfo(BaseModel):
    adults: int = 2
    children: int = 0
    luggage: int = 2


class PriceInfo(BaseModel):
    currency: str = "IDR"
    estimated_total: float = 0.0
    final_total: Optional[float] = None


# -----------------------------------------------------------------------------
# Database Models
# -----------------------------------------------------------------------------

class DriverUser(MongoBaseModel):
    name: str
    email: Optional[str] = None
    phone: str
    hashed_password: str
    photo_url: str = ""
    is_active: bool = True
    is_online: bool = False
    role: str = "driver"
    vehicle: VehicleInfo = Field(default_factory=VehicleInfo)
    rating: float = 5.0
    latest_location: Optional[Dict[str, float]] = None


class Booking(MongoBaseModel):
    booking_code: str
    customer: CustomerInfo = Field(default_factory=CustomerInfo)
    service_type: str = "airport_transfer"
    status: str = "pending"
    driver_id: Optional[PyObjectId] = None
    driver_snapshot: Optional[DriverSnapshot] = None
    pickup: LocationPoint = Field(default_factory=LocationPoint)
    destination: LocationPoint = Field(default_factory=LocationPoint)
    schedule: ScheduleInfo = Field(default_factory=ScheduleInfo)
    passengers: PassengersInfo = Field(default_factory=PassengersInfo)
    price: PriceInfo = Field(default_factory=PriceInfo)
    notes: str = ""


class BookingStatusLog(MongoBaseModel):
    booking_id: PyObjectId
    driver_id: Optional[PyObjectId] = None
    status: str
    note: str = ""


class DriverLocation(MongoBaseModel):
    driver_id: PyObjectId
    booking_id: Optional[PyObjectId] = None
    lat: float
    lng: float
    heading: Optional[float] = None
    speed: Optional[float] = None


# -----------------------------------------------------------------------------
# API Request/Response Schemas
# -----------------------------------------------------------------------------

class DriverLoginRequest(BaseModel):
    email_or_phone: str
    password: str


class RefreshTokenRequest(BaseModel):
    refresh_token: str


class OnlineStatusUpdate(BaseModel):
    is_online: bool


class BookingStatusUpdate(BaseModel):
    status: str
    note: str = ""


class DriverJobCompleteRequest(BaseModel):
    lat: float
    lng: float
    note: str = ""


class DriverRideOtpVerifyRequest(BaseModel):
    otp: str = Field(..., min_length=4, max_length=10)
    lat: Optional[float] = None
    lng: Optional[float] = None


class DriverLocationUpdate(BaseModel):
    lat: float
    lng: float
    booking_id: Optional[str] = None
    heading: Optional[float] = None
    speed: Optional[float] = None


class DriverCreateRequest(BaseModel):
    name: str
    email: Optional[str] = None
    phone: str
    password: str
    vehicle: VehicleInfo = Field(default_factory=VehicleInfo)


class AssignDriverRequest(BaseModel):
    driver_id: str
