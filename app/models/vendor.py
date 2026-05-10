"""
Vendor document model.
"""

from datetime import datetime
from enum import Enum
from typing import Optional
from pydantic import EmailStr, Field
from app.models.base import MongoBaseModel


class VendorType(str, Enum):
    TRANSPORT = "TRANSPORT"
    ACTIVITY = "ACTIVITY"


class VendorModel(MongoBaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    slug: str = Field(..., pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    email: EmailStr
    phone: Optional[str] = None
    description: Optional[str] = None
    logo_url: Optional[str] = None          # WebP path from image_engine
    vendor_type: VendorType = Field(default=VendorType.ACTIVITY)
    is_active: bool = False                 # Default false for new invitations
    rating: float = Field(default=0.0, ge=0, le=5)
    hashed_password: Optional[str] = None   # Set during activation
    
    # Modul 1: Invitation fields
    invitation_token: Optional[str] = None
    invitation_expires_at: Optional[datetime] = None
    pks_status: Optional[datetime] = None   # Boolean/Date: stored as date of signing if signed


class VendorCreateSchema(MongoBaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    email: EmailStr
    vendor_type: VendorType = Field(default=VendorType.ACTIVITY)

