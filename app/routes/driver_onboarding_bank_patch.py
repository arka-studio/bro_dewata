from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from bson import ObjectId
from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field
from pymongo import ReturnDocument

from app.core.auth_driver import require_driver
from app.core.database import get_collection
from app.routes import driver_api
from app.services import driver_onboarding_service as onboarding


_original_get_onboarding_status = onboarding.get_onboarding_status
_original_submit_onboarding = onboarding.submit_onboarding


class DriverBankAccountRequest(BaseModel):
    bank_name: str = Field(..., min_length=1)
    account_number: str = Field(..., min_length=3)
    account_holder_name: str = Field(..., min_length=1)


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _clean_text(value: Any) -> str:
    return str(value or "").strip()


def _normalize_account_number(value: Any) -> str:
    # Keep account number numeric and stable for matching/payments.
    return re.sub(r"\D+", "", str(value or ""))


def _bank_account_from_driver(driver: dict[str, Any] | None) -> dict[str, Any]:
    bank_account = (driver or {}).get("bank_account") or {}
    if not isinstance(bank_account, dict):
        return {}
    return bank_account


def _bank_account_complete(driver: dict[str, Any] | None) -> bool:
    bank_account = _bank_account_from_driver(driver)
    return all(
        _clean_text(bank_account.get(key))
        for key in ["bank_name", "account_number", "account_holder_name"]
    )


def _public_driver(driver: dict[str, Any]) -> dict[str, Any]:
    return onboarding._public_driver(driver)  # type: ignore[attr-defined]


def _steps_with_bank_account(original_steps: dict[str, Any], bank_step: str) -> dict[str, Any]:
    steps: dict[str, Any] = {}
    inserted = False
    for key, value in (original_steps or {}).items():
        steps[key] = value
        if key == "emergency_contact":
            steps["bank_account"] = bank_step
            inserted = True
    if not inserted:
        steps["bank_account"] = bank_step
    return steps


async def set_bank_account(driver_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    if not ObjectId.is_valid(str(driver_id)):
        raise HTTPException(status_code=400, detail="Invalid driver id")

    bank_name = _clean_text(payload.get("bank_name"))
    account_number = _normalize_account_number(payload.get("account_number"))
    account_holder_name = _clean_text(payload.get("account_holder_name"))

    missing = [
        key
        for key, value in {
            "bank_name": bank_name,
            "account_number": account_number,
            "account_holder_name": account_holder_name,
        }.items()
        if not value
    ]
    if missing:
        raise HTTPException(status_code=422, detail="Missing bank account fields: " + ", ".join(missing))
    if len(account_number) < 5 or len(account_number) > 30:
        raise HTTPException(status_code=422, detail="account_number must be 5-30 digits")
    if len(account_holder_name) < 2:
        raise HTTPException(status_code=422, detail="account_holder_name is too short")

    bank_account = {
        "bank_name": bank_name,
        "account_number": account_number,
        "account_holder_name": account_holder_name,
        "updated_at": _now_utc(),
    }
    result = await get_collection("driver_users").find_one_and_update(
        {"_id": ObjectId(str(driver_id))},
        {"$set": {"bank_account": bank_account, "updated_at": _now_utc()}},
        return_document=ReturnDocument.AFTER,
    )
    if not result:
        raise HTTPException(status_code=404, detail="Driver not found")
    return _public_driver(result)


async def get_onboarding_status_with_bank_account(driver_id: str) -> dict[str, Any]:
    status_state = await _original_get_onboarding_status(driver_id)
    driver = await onboarding.get_driver_or_404(driver_id)

    bank_step = "completed" if _bank_account_complete(driver) else "missing"
    steps = _steps_with_bank_account(dict(status_state.get("steps") or {}), bank_step)

    missing_steps = [key for key, value in steps.items() if value == "missing"]
    status_state["steps"] = steps
    status_state["missing_steps"] = missing_steps
    status_state["can_submit"] = not missing_steps
    status_state["bank_account"] = {
        "provided": steps["bank_account"] == "completed",
    }
    return status_state


async def submit_onboarding_with_bank_account(driver_id: str) -> dict[str, Any]:
    status_state = await get_onboarding_status_with_bank_account(driver_id)
    if not status_state.get("can_submit"):
        return {
            "ok": False,
            "message": "Required onboarding steps are missing.",
            "missing_steps": status_state.get("missing_steps") or [],
            "missing_requirements": status_state.get("missing_requirements") or [],
        }
    return await _original_submit_onboarding(driver_id)


# Patch service symbols used by existing route handlers at request time.
onboarding.set_bank_account = set_bank_account  # type: ignore[attr-defined]
onboarding.get_onboarding_status = get_onboarding_status_with_bank_account
onboarding.submit_onboarding = submit_onboarding_with_bank_account


if not getattr(driver_api.router, "brod_driver_bank_account_route_mounted", False):

    @driver_api.router.patch("/onboarding/bank-account")
    async def set_driver_bank_account(payload: DriverBankAccountRequest, driver: dict = Depends(require_driver)):
        driver_id = driver.get("driver_id")
        data = await set_bank_account(driver_id, payload.model_dump())
        return {"ok": True, "data": data}

    driver_api.router.brod_driver_bank_account_route_mounted = True
