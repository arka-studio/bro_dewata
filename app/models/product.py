"""
Product (Tour Package) document model.

A Product is a composed tour package built from:
  - A base activity (vendor + category + region)
  - Optional add-ons
  - A pricing rule set
"""

from typing import List, Optional
from pydantic import BaseModel, Field
from app.models.base import MongoBaseModel


class PricingRule(MongoBaseModel):
    """Embedded pricing rule for a product."""
    currency: str = Field(default="IDR", max_length=3)
    base_price: float = Field(..., ge=0)
    discount_pct: float = Field(default=0.0, ge=0, le=100)
    price_per_km: Optional[float] = Field(default=None, ge=0)
    min_charge: Optional[float] = Field(default=None, ge=0)
    price_6h: Optional[float] = Field(default=None, ge=0)
    price_10h: Optional[float] = Field(default=None, ge=0)
    price_12h: Optional[float] = Field(default=None, ge=0)

    @property
    def final_price(self) -> float:
        return round(self.base_price * (1 - self.discount_pct / 100), 2)


class TransportSpecifications(BaseModel):
    passenger_capacity: int = Field(default=0, ge=0)
    luggage_capacity: int = Field(default=0, ge=0)


class TransportDetail(MongoBaseModel):
    """FR-10: Transport-specific unit details."""
    unit_type: str = Field(..., description="e.g., Luxury SUV, Minivan")
    tier: str = Field(default="STANDARD", description="STANDARD, PREMIUM, or LUXURY")
    brand: str = Field(default="", description="e.g., Toyota")
    model: str = Field(default="", description="e.g., Alphard")
    year: Optional[str] = Field(default=None, description="Year or year range, e.g., '2022 - 2026' or '2024'")
    plate_number: Optional[str] = Field(default=None)
    exterior_photo_url: Optional[str] = Field(default=None)
    interior_photo_url: Optional[str] = Field(default=None)
    specifications: TransportSpecifications = Field(default_factory=TransportSpecifications)
    example_models: List[str] = Field(default_factory=list, description="Models in this group, e.g., ['Avanza', 'Xenia', 'Ertiga']")
    fleet_quantity: int = Field(default=1, ge=1, description="Total fleet stock for this vehicle group")
    is_group_booking: bool = Field(default=True, description="True if booking a vehicle group/category ('or Similar')")


class ActivityDetail(MongoBaseModel):
    """FR-12: Activity-specific location and scheduling."""
    coordinates: List[float] = Field(..., min_items=2, max_items=2, description="[longitude, latitude]")
    time_slots: List[str] = Field(default_factory=list, description="List of daily available slots, e.g., ['09:00', '14:00']")
    pickup_extra_charge: float = Field(default=0.0, ge=0)


class ProductModel(MongoBaseModel):
    """A composed tour package document."""
    name: str = Field(..., min_length=2, max_length=160)
    slug: str = Field(..., pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    vendor_slug: str = Field(..., description="Reference to vendors.slug")
    category_id: str = Field(..., description="Reference to master_categories.id")
    service_types: List[str] = Field(default_factory=list, description="Available service types")
    description: Optional[str] = None
    cover_url: Optional[str] = None           # WebP path from image_engine
    
    # FR-11: Amenities System
    amenities: List[str] = Field(default_factory=list, description="Embedded Array of Strings for facilities")
    
    # Specialized Details
    transport: Optional[TransportDetail] = None
    activity: Optional[ActivityDetail] = None
    
    add_ons: List[str] = Field(default_factory=list)
    pricing: Optional[PricingRule] = None
    is_published: bool = False
    rating: float = Field(default=0.0, ge=0, le=5)


class ProductCreateSchema(MongoBaseModel):
    """Input schema for creating a new product."""
    name: str = Field(..., min_length=2, max_length=160)
    slug: str = Field(..., pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    vendor_slug: str
    category_id: str
    service_types: List[str] = Field(default_factory=list)
    description: Optional[str] = None
    amenities: List[str] = Field(default_factory=list)
    transport: Optional[TransportDetail] = None
    activity: Optional[ActivityDetail] = None
    add_ons: List[str] = Field(default_factory=list)
    pricing: Optional[PricingRule] = None


class RentalCategory(MongoBaseModel):
    """Rental Category (Vehicle unit category) document model / Pydantic schema."""
    name: str = Field(..., min_length=2, max_length=160)
    slug: str = Field(..., pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    vendor_slug: Optional[str] = Field(default=None)
    brand: Optional[str] = Field(default=None)
    model: Optional[str] = Field(default=None)
    year: Optional[str] = Field(default=None, description="Single year or range string e.g. '2022 - 2026' or '2024'")
    plate_number: Optional[str] = Field(default=None)
    unit_type: str = Field(default="other")
    rental_type: str = Field(default="self_drive")
    transmission: str = Field(default="automatic")
    fuel: str = Field(default="petrol")
    passenger_capacity: int = Field(default=0, ge=0)
    luggage_capacity: int = Field(default=0, ge=0)
    fleet_quantity: int = Field(default=1, ge=1)
    daily_price: float = Field(default=0.0, ge=0)
    deposit_amount: float = Field(default=0.0, ge=0)
    delivery_fee: float = Field(default=0.0, ge=0)
    min_days: int = Field(default=1, ge=1)
    is_insurance_included: bool = Field(default=False)
    insurance_daily_fee: Optional[float] = Field(default=0.0, ge=0)
    insurance_coverage_notes: Optional[str] = Field(default=None)
    documents_required: List[str] = Field(default_factory=list)
    terms: List[str] = Field(default_factory=list)
    unit_status: str = Field(default="available")
    description: Optional[str] = Field(default=None)
    internal_notes: Optional[str] = Field(default=None)
    cover_url: Optional[str] = Field(default=None)
    images: List[str] = Field(default_factory=list)


class RentalCategoryCreateSchema(MongoBaseModel):
    """Input schema for creating/updating a Rental Category."""
    name: str = Field(..., min_length=2, max_length=160)
    slug: Optional[str] = Field(default="")
    brand: Optional[str] = Field(default="")
    model: Optional[str] = Field(default="")
    year: Optional[str] = Field(default=None, description="Year range or single year, e.g. '2022 - 2026' or '2024'")
    vendor_slug: Optional[str] = Field(default="")
    unit_type: Optional[str] = Field(default="other")
    rental_type: Optional[str] = Field(default="self_drive")
    transmission: Optional[str] = Field(default="automatic")
    fuel: Optional[str] = Field(default="petrol")
    passenger_capacity: Optional[int] = Field(default=0, ge=0)
    luggage_capacity: Optional[int] = Field(default=0, ge=0)
    daily_price: Optional[float] = Field(default=0.0, ge=0)
    deposit_amount: Optional[float] = Field(default=0.0, ge=0)
    delivery_fee: Optional[float] = Field(default=0.0, ge=0)
    min_days: Optional[int] = Field(default=1, ge=1)
    currency: Optional[str] = Field(default="USD")
    is_insurance_included: Optional[bool] = Field(default=False)
    insurance_daily_fee: Optional[float] = Field(default=0.0, ge=0)
    insurance_coverage_notes: Optional[str] = Field(default="")
    documents_required: Optional[str] = Field(default="")
    terms: Optional[str] = Field(default="")
    unit_status: Optional[str] = Field(default="available")
    description: Optional[str] = Field(default="")
    internal_notes: Optional[str] = Field(default="")

