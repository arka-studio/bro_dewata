from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone

import pytest
from bson import ObjectId

from app.services import driver_assignment_service as svc


class Result:
    def __init__(self, modified_count=0, matched_count=0, inserted_id=None):
        self.modified_count = modified_count
        self.matched_count = matched_count
        self.inserted_id = inserted_id


class FakeCursor:
    def __init__(self, docs):
        self.docs = docs

    def sort(self, key, direction=None):
        if isinstance(key, list):
            for field, direction_value in reversed(key):
                self.docs.sort(key=lambda doc: _get(doc, field), reverse=direction_value == -1)
        else:
            self.docs.sort(key=lambda doc: _get(doc, key), reverse=direction == -1)
        return self

    async def to_list(self, length=None):
        if length is None:
            return [deepcopy(doc) for doc in self.docs]
        return [deepcopy(doc) for doc in self.docs[:length]]


class FakeCollection:
    def __init__(self, docs=None):
        self.docs = [deepcopy(doc) for doc in (docs or [])]
        self.indexes = []

    async def create_index(self, spec, unique=False):
        self.indexes.append((spec, unique))
        return str(spec)

    async def find_one(self, query, projection=None, sort=None):
        docs = [doc for doc in self.docs if _matches(doc, query)]
        if sort:
            for field, direction in reversed(sort):
                docs.sort(key=lambda doc: _get(doc, field), reverse=direction == -1)
        return deepcopy(docs[0]) if docs else None

    def find(self, query):
        return FakeCursor([doc for doc in self.docs if _matches(doc, query)])

    async def insert_one(self, doc):
        new_doc = deepcopy(doc)
        new_doc.setdefault("_id", ObjectId())
        self.docs.append(new_doc)
        return Result(inserted_id=new_doc["_id"])

    async def update_one(self, query, update, upsert=False):
        for doc in self.docs:
            if _matches(doc, query):
                _apply_update(doc, update)
                return Result(modified_count=1, matched_count=1)
        return Result(modified_count=0, matched_count=0)

    async def update_many(self, query, update):
        modified = 0
        matched = 0
        for doc in self.docs:
            if _matches(doc, query):
                matched += 1
                _apply_update(doc, update)
                modified += 1
        return Result(modified_count=modified, matched_count=matched)

    async def find_one_and_update(self, query, update, return_document=None, upsert=False):
        for doc in self.docs:
            if _matches(doc, query):
                _apply_update(doc, update)
                return deepcopy(doc)
        if upsert:
            doc = deepcopy(query)
            _apply_update(doc, update)
            doc.setdefault("_id", ObjectId())
            self.docs.append(doc)
            return deepcopy(doc)
        return None


class FakeDB:
    def __init__(self, collections):
        self.collections = collections

    def __call__(self, name):
        return self.collections[name]


def _get(doc, dotted, default=None):
    value = doc
    for part in str(dotted).split("."):
        if not isinstance(value, dict) or part not in value:
            return default
        value = value[part]
    return value


def _set(doc, dotted, value):
    current = doc
    parts = str(dotted).split(".")
    for part in parts[:-1]:
        current = current.setdefault(part, {})
    current[parts[-1]] = value


def _unset(doc, dotted):
    current = doc
    parts = str(dotted).split(".")
    for part in parts[:-1]:
        current = current.get(part, {}) if isinstance(current, dict) else {}
    if isinstance(current, dict):
        current.pop(parts[-1], None)


def _exists(doc, dotted):
    value = doc
    for part in str(dotted).split("."):
        if not isinstance(value, dict) or part not in value:
            return False
        value = value[part]
    return True


def _matches(doc, query):
    for key, expected in (query or {}).items():
        if key == "$or":
            if not any(_matches(doc, item) for item in expected):
                return False
            continue
        actual = _get(doc, key)
        if isinstance(expected, dict):
            for op, value in expected.items():
                if op == "$gt" and not (actual is not None and actual > value):
                    return False
                if op == "$gte" and not (actual is not None and actual >= value):
                    return False
                if op == "$lte" and not (actual is not None and actual <= value):
                    return False
                if op == "$ne" and actual == value:
                    return False
                if op == "$in" and actual not in value:
                    return False
                if op == "$nin" and actual in value:
                    return False
                if op == "$exists" and bool(value) != _exists(doc, key):
                    return False
            continue
        if actual != expected:
            return False
    return True


def _apply_update(doc, update):
    for key, value in update.get("$set", {}).items():
        _set(doc, key, value)
    for key in update.get("$unset", {}):
        _unset(doc, key)
    for key, value in update.get("$inc", {}).items():
        _set(doc, key, (_get(doc, key, 0) or 0) + value)
    for key, value in update.get("$addToSet", {}).items():
        current = _get(doc, key)
        if not isinstance(current, list):
            current = []
            _set(doc, key, current)
        if value not in current:
            current.append(value)


@pytest.fixture
def seed(monkeypatch):
    now = datetime.now(timezone.utc)
    driver_id = ObjectId()
    other_driver_id = ObjectId()
    booking_id = ObjectId()
    offer_id = ObjectId()
    booking = {
        "_id": booking_id,
        "booking_code": "BD-AT-TEST-0001",
        "service_type": "airport_transfer",
        "payment_status": "paid",
        "status": "awaiting_driver",
        "assignment": {
            "status": "offered",
            "current_offer_id": offer_id,
            "current_offer_driver_id": driver_id,
            "current_offer_expires_at": now + timedelta(seconds=60),
        },
    }
    offer = {
        "_id": offer_id,
        "booking_id": booking_id,
        "booking_collection": "bookings",
        "booking_code": "BD-AT-TEST-0001",
        "driver_id": driver_id,
        "driver_snapshot": {"name": "Driver"},
        "service_type": "airport_transfer",
        "status": "offered",
        "offered_at": now,
        "expires_at": now + timedelta(seconds=60),
        "created_at": now,
        "updated_at": now,
    }
    db = {
        "driver_users": FakeCollection([
            {"_id": driver_id, "is_active": True, "is_online": True, "status": "approved", "verification_status": "approved"},
            {"_id": other_driver_id, "is_active": True, "is_online": True, "status": "approved", "verification_status": "approved"},
        ]),
        "bookings": FakeCollection([booking]),
        "driver_job_offers": FakeCollection([offer]),
        "driver_assignment_state": FakeCollection([]),
    }
    monkeypatch.setattr(svc, "get_collection", FakeDB(db))
    monkeypatch.setattr(svc, "dispatch_paid_booking", _noop_dispatch)
    return {"now": now, "driver_id": driver_id, "other_driver_id": other_driver_id, "booking_id": booking_id, "offer_id": offer_id, "db": db}


async def _noop_dispatch(*_args, **_kwargs):
    return {"ok": False, "reason": "noop"}


@pytest.mark.asyncio
async def test_poll_returns_active_offer_when_booking_is_really_offerable(seed):
    result = await svc.poll_driver_job(str(seed["driver_id"]))

    assert result["has_job"] is True
    assert result["reason"] == "active_offer"
    assert result["job"]["status"] == "offered"
    assert result["job"]["preview"]["status"] == "offered"
    assert result["seconds_remaining"] > 0


@pytest.mark.asyncio
async def test_driver_with_future_job_more_than_12_hours_away_remains_available(seed):
    now = seed["now"]
    seed["db"]["bookings"].docs = [{
        "_id": ObjectId(),
        "driver_id": seed["driver_id"],
        "status": "assigned",
        "schedule": {"pickup_datetime": now + timedelta(hours=13)},
    }]

    available, reason, available_at = await svc._driver_assignment_availability(seed["driver_id"], now)

    assert available is True
    assert reason == "available"
    assert available_at is None


@pytest.mark.asyncio
async def test_driver_is_blocked_12_hours_before_scheduled_job(seed):
    now = seed["now"]
    pickup_at = now + timedelta(hours=12)
    seed["db"]["bookings"].docs = [{
        "_id": ObjectId(),
        "driver_id": seed["driver_id"],
        "status": "assigned",
        "schedule": {"pickup_datetime": pickup_at},
    }]

    available, reason, available_at = await svc._driver_assignment_availability(seed["driver_id"], now)

    assert available is False
    assert reason == "scheduled_job_within_12_hours"
    assert available_at == pickup_at


@pytest.mark.asyncio
async def test_driver_is_blocked_during_ride_and_for_two_hours_after_actual_completion(seed):
    now = seed["now"]
    seed["db"]["bookings"].docs = [{
        "_id": ObjectId(),
        "driver_id": seed["driver_id"],
        "status": "on_trip",
        "started_at": now - timedelta(minutes=30),
    }]
    available, reason, _ = await svc._driver_assignment_availability(seed["driver_id"], now)
    assert available is False
    assert reason == "ride_in_progress"

    completed_at = now - timedelta(hours=1)
    seed["db"]["bookings"].docs[0].update({"status": "completed", "completed_at": completed_at})
    available, reason, available_at = await svc._driver_assignment_availability(seed["driver_id"], now)
    assert available is False
    assert reason == "post_job_cooldown"
    assert available_at == completed_at + timedelta(hours=2)

    available, reason, _ = await svc._driver_assignment_availability(
        seed["driver_id"], completed_at + timedelta(hours=2)
    )
    assert available is True
    assert reason == "available"


@pytest.mark.asyncio
async def test_offer_from_previous_search_cycle_does_not_block_driver(seed):
    already_offered = await svc._driver_already_offered(seed["booking_id"], seed["driver_id"], search_cycle=2)

    assert already_offered is False


@pytest.mark.asyncio
async def test_admin_restart_opens_new_search_cycle_and_is_not_repeatable_while_searching(seed):
    booking = seed["db"]["bookings"].docs[0]
    booking["status"] = "no_driver_available"
    booking["payment_status"] = "paid"
    booking["assignment"] = {
        "status": "no_driver_available",
        "search_stopped": True,
        "search_cycle": 1,
        "excluded_driver_ids": [seed["driver_id"]],
    }

    first = await svc.restart_driver_search(seed["booking_id"], requested_by="admin-test")
    second = await svc.restart_driver_search(seed["booking_id"], requested_by="admin-test")

    assert first["reason"] == "noop"
    assert first["search_cycle"] == 2
    assert booking["status"] == "awaiting_driver"
    assert booking["assignment"]["search_cycle"] == 2
    assert "search_stopped" not in booking["assignment"]
    assert "excluded_driver_ids" not in booking["assignment"]
    assert second["ok"] is False
    assert second["reason"] == "booking_not_waiting_for_retry"


@pytest.mark.asyncio
async def test_admin_cannot_restart_driver_search_after_pickup_time(seed):
    booking = seed["db"]["bookings"].docs[0]
    booking["status"] = "no_driver_available"
    booking["payment_status"] = "paid"
    booking["schedule"] = {"pickup_datetime": datetime.now(timezone.utc) - timedelta(minutes=1)}
    booking["assignment"] = {
        "status": "no_driver_available",
        "search_stopped": True,
        "search_cycle": 1,
    }

    result = await svc.restart_driver_search(seed["booking_id"], requested_by="admin-test")

    assert result == {"ok": False, "reason": "pickup_time_passed"}
    assert booking["status"] == "no_driver_available"
    assert booking["assignment"]["search_cycle"] == 1


@pytest.mark.asyncio
async def test_accept_success_and_poll_after_accept_returns_no_offer(seed):
    accepted = await svc.accept_job(str(seed["driver_id"]), str(seed["booking_id"]))
    after_poll = await svc.poll_driver_job(str(seed["driver_id"]))
    booking = seed["db"]["bookings"].docs[0]
    offer = seed["db"]["driver_job_offers"].docs[0]

    assert accepted["ok"] is True
    assert booking["status"] == "assigned"
    assert booking["driver_id"] == seed["driver_id"]
    assert booking["assignment"]["status"] == "accepted"
    assert offer["status"] == "accepted"
    assert after_poll["has_job"] is False
    assert after_poll["reason"] == "no_active_offer"
    assert after_poll["seconds_remaining"] == 0
    assert after_poll["job"] is None


@pytest.mark.asyncio
async def test_offered_offer_with_assigned_booking_is_ignored_and_invalidated(seed):
    booking = seed["db"]["bookings"].docs[0]
    booking["status"] = "assigned"
    booking["driver_id"] = seed["driver_id"]

    result = await svc.poll_driver_job(str(seed["driver_id"]))

    assert result["has_job"] is False
    assert seed["db"]["driver_job_offers"].docs[0]["status"] == "invalid"
    assert seed["db"]["driver_job_offers"].docs[0]["invalid_reason"] == "booking_already_assigned"


@pytest.mark.asyncio
async def test_stale_offered_offer_with_accepted_assignment_is_ignored(seed):
    seed["db"]["bookings"].docs[0]["assignment"]["status"] = "accepted"

    result = await svc.poll_driver_job(str(seed["driver_id"]))

    assert result["has_job"] is False
    assert seed["db"]["driver_job_offers"].docs[0]["status"] == "invalid"


@pytest.mark.asyncio
async def test_expired_offer_is_ignored(seed):
    seed["db"]["driver_job_offers"].docs[0]["expires_at"] = datetime.now(timezone.utc) - timedelta(seconds=1)

    result = await svc.poll_driver_job(str(seed["driver_id"]))

    assert result["has_job"] is False
    assert result["job"] is None


@pytest.mark.asyncio
async def test_offer_for_other_driver_is_ignored(seed):
    result = await svc.poll_driver_job(str(seed["other_driver_id"]))

    assert result["has_job"] is False
    assert result["job"] is None


@pytest.mark.asyncio
async def test_two_drivers_cannot_accept_same_booking(seed):
    now = datetime.now(timezone.utc)
    other_offer_id = ObjectId()
    seed["db"]["driver_job_offers"].docs.append({
        "_id": other_offer_id,
        "booking_id": seed["booking_id"],
        "booking_collection": "bookings",
        "booking_code": "BD-AT-TEST-0001",
        "driver_id": seed["other_driver_id"],
        "driver_snapshot": {"name": "Other"},
        "service_type": "airport_transfer",
        "status": "offered",
        "expires_at": now + timedelta(seconds=60),
        "created_at": now,
        "updated_at": now,
    })

    first = await svc.accept_job(str(seed["driver_id"]), str(seed["booking_id"]))
    second = await svc.accept_job(str(seed["other_driver_id"]), str(seed["booking_id"]))

    assert first["ok"] is True
    assert second["ok"] is False
    assert second["reason"] in {"booking_already_assigned", "booking_no_longer_offerable", "active_offer_not_found"}
    assert seed["db"]["bookings"].docs[0]["driver_id"] == seed["driver_id"]


@pytest.mark.asyncio
async def test_reject_makes_offer_disappear(seed):
    result = await svc.reject_job(str(seed["driver_id"]), str(seed["booking_id"]), "busy")
    poll = await svc.poll_driver_job(str(seed["driver_id"]))

    assert result["reason"] == "noop"
    assert seed["db"]["driver_job_offers"].docs[0]["status"] == "rejected"
    assert poll["has_job"] is False


@pytest.mark.asyncio
async def test_cancelled_completed_booking_is_never_returned(seed):
    for status in ["cancelled", "completed"]:
        seed["db"]["bookings"].docs[0]["status"] = status
        seed["db"]["bookings"].docs[0]["assignment"]["status"] = "offered"
        seed["db"]["driver_job_offers"].docs[0]["status"] = "offered"
        poll = await svc.poll_driver_job(str(seed["driver_id"]))
        assert poll["has_job"] is False


@pytest.mark.asyncio
async def test_accept_is_idempotent(seed):
    first = await svc.accept_job(str(seed["driver_id"]), str(seed["booking_id"]))
    second = await svc.accept_job(str(seed["driver_id"]), str(seed["booking_id"]))

    assert first["ok"] is True
    assert second["ok"] is True
    assert second["reason"] == "already_accepted"
    accepted_offers = [o for o in seed["db"]["driver_job_offers"].docs if o["status"] == "accepted"]
    assert len(accepted_offers) == 1
