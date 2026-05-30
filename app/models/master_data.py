"""
Master Data document models.

Collections:
  - master_categories: activity/experience categories (e.g. Water Sports)
  - master_regions:    Bali geographical regions (e.g. Seminyak)
"""

from typing import Optional
from pydantic import BaseModel, Field
from app.models.base import MongoBaseModel


class CategoryModel(MongoBaseModel):
    """A single activity/experience category."""
    id_slug: str = Field(..., alias="id", description="URL-safe identifier, e.g. 'water-sports'")
    label: str = Field(..., min_length=2, max_length=80)
    description: Optional[str] = None
    is_active: bool = True
    is_popular: bool = False


class RegionModel(MongoBaseModel):
    """A Bali geographical region."""
    id_slug: str = Field(..., alias="id", description="URL-safe identifier, e.g. 'seminyak'")
    label: str = Field(..., min_length=2, max_length=80)
    description: Optional[str] = None
    is_active: bool = True


class DistancePricingModel(BaseModel):
    base_price: float = Field(default=0.0, ge=0)
    price_per_km: float = Field(default=0.0, ge=0)
    min_charge: float = Field(default=0.0, ge=0)


class HourlyPricingModel(BaseModel):
    price_6h: float = Field(default=0.0, ge=0)
    price_12h: float = Field(default=0.0, ge=0)
    overtime_per_hour: float = Field(default=0.0, ge=0)


class TierPricingModel(BaseModel):
    currency: str = Field(default="IDR")
    distance: DistancePricingModel = Field(default_factory=DistancePricingModel)
    hourly: HourlyPricingModel = Field(default_factory=HourlyPricingModel)


class TierModel(MongoBaseModel):
    """A transport service tier (e.g. Standard, Premium, Luxury)."""
    id_slug: str = Field(..., alias="id", description="URL-safe identifier, e.g. 'standard'")
    label: str = Field(..., min_length=2, max_length=80)
    description: Optional[str] = None
    cover_url: Optional[str] = None
    is_active: bool = True
    pricing: Optional[TierPricingModel] = Field(default_factory=TierPricingModel)

