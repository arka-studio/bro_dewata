"""
Admin user document model.
Stored in the `admin_users` MongoDB collection.
"""

from typing import Optional
from pydantic import EmailStr, Field
from app.models.base import MongoBaseModel


class AdminUser(MongoBaseModel):
    """Admin user document."""
    email: EmailStr
    hashed_password: str
    full_name: str = Field(..., min_length=2, max_length=120)
    role: str = Field(default="admin")   # admin | super_admin
    is_active: bool = True
