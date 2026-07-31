from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.core.database import get_collection


def property_needs_image_request(doc: dict[str, Any]) -> bool:
    """Return whether a public property page may safely request its images."""
    enrichment = doc.get("enrichment") or {}
    status = str(enrichment.get("image_status") or "").strip().lower()
    address = doc.get("alamat") or {}

    return bool(
        doc.get("_id")
        and doc.get("slug")
        and (doc.get("nama_tempat") or doc.get("name"))
        and address.get("alamat_lengkap")
        and not (doc.get("images") or [])
        and not doc.get("cover_url")
        and doc.get("mandatory_lock") is not True
        and enrichment.get("image_requested") is not True
        and status not in {"processing", "completed"}
    )


async def enqueue_missing_property_images(doc: dict[str, Any]) -> bool:
    """
    Put a property without images on the existing Playwright worker queue.

    The update is conditional so concurrent public page views cannot create
    duplicate requests or revive a property that has already received images.
    """
    if not property_needs_image_request(doc):
        return False

    now = datetime.now(timezone.utc)
    result = await get_collection("properties").update_one(
        {
            "_id": doc["_id"],
            "mandatory_lock": {"$ne": True},
            "enrichment.image_requested": {"$ne": True},
            "enrichment.image_status": {"$nin": ["processing", "completed"]},
            "$and": [
                {"$or": [{"images": {"$exists": False}}, {"images": []}]},
                {
                    "$or": [
                        {"cover_url": {"$exists": False}},
                        {"cover_url": None},
                        {"cover_url": ""},
                    ]
                },
            ],
        },
        {
            "$set": {
                "enrichment.image_requested": True,
                "enrichment.image_status": "pending",
                "enrichment.image_requested_at": now,
                "enrichment.image_requested_by": "public_missing_image",
                "enrichment.image_retry_count": 0,
                "updated_at": now,
            },
            "$unset": {
                "enrichment.image_error": "",
                "enrichment.image_failed_at": "",
                "enrichment.image_worker_id": "",
            },
        },
    )
    return bool(result.modified_count)
