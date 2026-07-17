from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from bson import ObjectId
from fastapi import Depends, HTTPException

from app.core.auth_driver import require_driver
from app.core.database import get_collection
from app.routes import driver_api


_original_poll_driver_job = driver_api.poll_driver_job


def _serialize_seen_at(value: Any) -> str | None:
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc).isoformat()
    if value:
        return str(value)
    return None


async def _poll_driver_job_with_seen_flag(driver_id: str) -> dict[str, Any]:
    """Add non-breaking is_new metadata to the existing driver poll response.

    Mobile keeps polling every 5 seconds. The same active offer can still be returned
    until timeout, but the app can play ringtone only when job.is_new is true.
    """
    result = await _original_poll_driver_job(driver_id)
    job = result.get("job") if isinstance(result, dict) else None
    if not isinstance(job, dict):
        return result

    offer_id = job.get("offer_id")
    if not offer_id or not ObjectId.is_valid(str(offer_id)) or not ObjectId.is_valid(str(driver_id)):
        job.setdefault("is_new", True)
        return result

    offer = await get_collection("driver_job_offers").find_one(
        {"_id": ObjectId(str(offer_id)), "driver_id": ObjectId(str(driver_id))},
        {"seen_at": 1, "seen_by_driver": 1},
    )
    seen_at = (offer or {}).get("seen_at")
    is_seen = bool((offer or {}).get("seen_by_driver") or seen_at)
    job["is_new"] = not is_seen
    job["seen_at"] = _serialize_seen_at(seen_at)
    return result


# driver_api.poll_jobs looks up this module-level name at request time, so replacing it
# here enriches GET /api/driver/jobs/poll without changing the mobile response contract.
driver_api.poll_driver_job = _poll_driver_job_with_seen_flag


@driver_api.router.post("/job-offers/{offer_id}/seen")
async def mark_job_offer_seen(offer_id: str, driver: dict = Depends(require_driver)):
    driver_id = driver.get("driver_id")
    if not ObjectId.is_valid(str(offer_id)) or not ObjectId.is_valid(str(driver_id)):
        raise HTTPException(status_code=400, detail="Invalid offer id")

    now = datetime.now(timezone.utc)
    offers = get_collection("driver_job_offers")
    offer = await offers.find_one_and_update(
        {
            "_id": ObjectId(str(offer_id)),
            "driver_id": ObjectId(str(driver_id)),
            "status": "offered",
        },
        {
            "$set": {
                "seen_by_driver": True,
                "seen_at": now,
                "updated_at": now,
            }
        },
        return_document=True,
    )
    if not offer:
        raise HTTPException(status_code=404, detail="Active offer not found")

    return {
        "ok": True,
        "data": {
            "offer_id": str(offer.get("_id")),
            "booking_id": str(offer.get("booking_id") or ""),
            "seen": True,
            "seen_at": now.isoformat(),
        },
    }
