from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone

import pytest
from bson import ObjectId
from fastapi import HTTPException

from app.routes import driver_onboarding_bank_patch as bank_patch


class FakeCollection:
    def __init__(self, docs=None):
        self.docs = [deepcopy(doc) for doc in (docs or [])]

    async def find_one_and_update(self, query, update, return_document=None):
        for doc in self.docs:
            if _matches(doc, query):
                _apply_update(doc, update)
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


def _matches(doc, query):
    for key, expected in (query or {}).items():
        actual = _get(doc, key)
        if actual != expected:
            return False
    return True


def _apply_update(doc, update):
    for key, value in update.get("$set", {}).items():
        _set(doc, key, value)


@pytest.fixture
def driver_id():
    return ObjectId()


@pytest.mark.asyncio
async def test_set_bank_account_stores_clean_required_fields(monkeypatch, driver_id):
    db = {
        "driver_users": FakeCollection([
            {"_id": driver_id, "name": "Budi", "phone": "628123456789", "created_at": datetime.now(timezone.utc)}
        ])
    }
    monkeypatch.setattr(bank_patch, "get_collection", FakeDB(db))

    result = await bank_patch.set_bank_account(
        str(driver_id),
        {
            "bank_name": " BCA ",
            "account_number": "123-456 7890",
            "account_holder_name": " Budi Santoso ",
        },
    )

    bank_account = result["bank_account"]
    assert bank_account["bank_name"] == "BCA"
    assert bank_account["account_number"] == "1234567890"
    assert bank_account["account_holder_name"] == "Budi Santoso"


@pytest.mark.asyncio
async def test_set_bank_account_requires_minimum_fields(driver_id):
    with pytest.raises(HTTPException) as exc:
        await bank_patch.set_bank_account(
            str(driver_id),
            {"bank_name": "BCA", "account_number": "", "account_holder_name": "Budi"},
        )

    assert exc.value.status_code == 422
    assert "account_number" in str(exc.value.detail)


@pytest.mark.asyncio
async def test_onboarding_status_requires_bank_account(monkeypatch, driver_id):
    async def fake_original_status(_driver_id):
        return {
            "driver_id": str(driver_id),
            "steps": {
                "basic_profile": "completed",
                "driver_type": "completed",
                "services": "completed",
                "emergency_contact": "completed",
                "vehicle": "not_required",
                "documents": "completed",
            },
            "can_submit": True,
            "missing_steps": [],
            "missing_requirements": [],
        }

    async def fake_get_driver_or_404(_driver_id):
        return {"_id": driver_id, "bank_account": {}}

    monkeypatch.setattr(bank_patch, "_original_get_onboarding_status", fake_original_status)
    monkeypatch.setattr(bank_patch.onboarding, "get_driver_or_404", fake_get_driver_or_404)

    result = await bank_patch.get_onboarding_status_with_bank_account(str(driver_id))

    assert result["steps"]["bank_account"] == "missing"
    assert result["can_submit"] is False
    assert "bank_account" in result["missing_steps"]
    assert result["bank_account"] == {"provided": False}


@pytest.mark.asyncio
async def test_submit_onboarding_blocks_when_bank_account_missing(monkeypatch, driver_id):
    async def fake_status(_driver_id):
        return {
            "steps": {"bank_account": "missing"},
            "can_submit": False,
            "missing_steps": ["bank_account"],
            "missing_requirements": [],
        }

    monkeypatch.setattr(bank_patch, "get_onboarding_status_with_bank_account", fake_status)

    result = await bank_patch.submit_onboarding_with_bank_account(str(driver_id))

    assert result["ok"] is False
    assert result["missing_steps"] == ["bank_account"]


@pytest.mark.asyncio
async def test_submit_onboarding_delegates_when_bank_account_complete(monkeypatch, driver_id):
    async def fake_status(_driver_id):
        return {
            "steps": {"bank_account": "completed"},
            "can_submit": True,
            "missing_steps": [],
            "missing_requirements": [],
        }

    async def fake_original_submit(_driver_id):
        return {"ok": True, "message": "Registration submitted for admin review.", "data": {"_id": str(driver_id)}}

    monkeypatch.setattr(bank_patch, "get_onboarding_status_with_bank_account", fake_status)
    monkeypatch.setattr(bank_patch, "_original_submit_onboarding", fake_original_submit)

    result = await bank_patch.submit_onboarding_with_bank_account(str(driver_id))

    assert result["ok"] is True
