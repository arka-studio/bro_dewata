from datetime import datetime, timedelta, timezone

import pytest
from bson import ObjectId

from app.services import booking_service
from app.services.booking_service import BALI_TZ, BookingService


class FakeCursor:
    def __init__(self, docs):
        self.docs = docs

    async def to_list(self, length):
        return self.docs[:length]


class FakeCollection:
    def __init__(self, docs):
        self.docs = docs
        self.last_query = None

    async def find_one(self, query, projection=None):
        return self.docs[0] if self.docs else None

    def find(self, query):
        self.last_query = query
        return FakeCursor(self.docs)


@pytest.mark.asyncio
async def test_driver_earnings_returns_daily_and_weekly_totals(monkeypatch):
    driver_id = ObjectId()
    now_bali = datetime.now(BALI_TZ)
    earlier_this_week = now_bali - timedelta(days=now_bali.weekday())
    earlier_this_week = earlier_this_week.replace(hour=1, minute=0, second=0, microsecond=0)
    bookings = FakeCollection([
        {
            "driver_id": driver_id,
            "status": "completed",
            "completed_at": now_bali.astimezone(timezone.utc),
            "pricing": {"final_amount": 300_000, "currency": "IDR"},
        },
        {
            "driver_id": driver_id,
            "status": "completed",
            "completed_at": earlier_this_week.astimezone(timezone.utc),
            "pricing": {"total_estimate": 200_000, "currency": "IDR"},
        },
    ])
    collections = {
        "driver_users": FakeCollection([{"_id": driver_id}]),
        "bookings": bookings,
    }
    monkeypatch.setattr(booking_service, "get_collection", lambda name: collections[name])

    result = await BookingService.get_driver_earnings(str(driver_id))

    expected_daily_jobs = 2 if earlier_this_week.date() == now_bali.date() else 1
    expected_daily_amount = 500_000 if expected_daily_jobs == 2 else 300_000
    assert result["timezone"] == "Asia/Makassar"
    assert result["daily"]["completed_jobs"] == expected_daily_jobs
    assert result["daily"]["amount"] == expected_daily_amount
    assert result["weekly"]["completed_jobs"] == 2
    assert result["weekly"]["amount"] == 500_000
    assert bookings.last_query["driver_id"] == driver_id
    assert bookings.last_query["status"] == "completed"
