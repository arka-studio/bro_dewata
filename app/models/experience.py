from typing import Optional
from pydantic import Field
from .base import MongoBaseModel

class ActivityDetails(MongoBaseModel):
    """Specific details for Activity experiences."""
    price_adult: int = Field(..., description="Price for adults in IDR")
    price_child: int = Field(..., description="Price for children in IDR")
    min_pax: int = Field(default=2, description="Minimum number of participants")
    sessions: str = Field(..., description="Comma-separated times, e.g., '09:00, 13:00'")
    meeting_point_lat: float = Field(..., description="Latitude of the meeting point")
    meeting_point_lng: float = Field(..., description="Longitude of the meeting point")

class ActivityExperience(MongoBaseModel):
    """Main Experience model for the ACTIVITY category."""
    vendor_id: str = Field(..., description="ObjectId representation of the vendor")
    name: str = Field(..., description="Name of the activity")
    category: str = Field(default="ACTIVITY", description="Hardcoded category type")
    status: str = Field(default="DRAFT", description="Workflow status")
    activity_details: ActivityDetails = Field(..., description="Nested activity-specific data")
