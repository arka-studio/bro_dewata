from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, time
from typing import Any

from app.services.rental_availability_service import RentalPeriod

MINUTES_PER_DAY = 24 * 60


class RentalPricingError(ValueError):
    pass


def _amount(value: Any) -> int:
    try:
        return int(round(float(value or 0)))
    except Exception:
        return 0


def _parse_time(value: str | None, field_name: str) -> time:
    text = str(value or "").strip()
    if not text:
        raise RentalPricingError(f"{field_name} is required")
    try:
        return time.fromisoformat(text[:5])
    except Exception as exc:
        raise RentalPricingError(f"{field_name} must use HH:MM format") from exc


def _period_datetimes(period: RentalPeriod) -> tuple[datetime, datetime]:
    start_time = _parse_time(period.start_time, "start_time")
    end_time = _parse_time(period.end_time, "end_time")
    start_dt = datetime.combine(period.start_date, start_time)
    end_dt = datetime.combine(period.end_date, end_time)
    if end_dt <= start_dt:
        raise RentalPricingError("Return date/time must be after pickup date/time")
    return start_dt, end_dt


@dataclass(frozen=True)
class RentalPricingPolicy:
    include_return_day: bool = True
    deposit_payable_online: bool = False
    grace_minutes: int = 60
    overtime_hourly_rate_percent: float = 10.0
    max_overtime_hours: int = 5
    overtime_payable_online: bool = False


def _billing_breakdown(period: RentalPeriod, policy: RentalPricingPolicy) -> dict[str, Any]:
    start_dt, end_dt = _period_datetimes(period)
    duration_minutes = int(math.ceil((end_dt - start_dt).total_seconds() / 60))
    if duration_minutes <= 0:
        raise RentalPricingError("Rental duration must be greater than zero")

    if duration_minutes <= MINUTES_PER_DAY:
        chargeable_days = 1
        remaining_minutes = 0
        grace_used_minutes = 0
        estimated_overtime_minutes = 0
        estimated_overtime_hours = 0
        extra_day_from_overtime = False
    else:
        base_days = duration_minutes // MINUTES_PER_DAY
        remaining_minutes = duration_minutes % MINUTES_PER_DAY
        grace_minutes = max(0, int(policy.grace_minutes or 0))
        if remaining_minutes <= grace_minutes:
            chargeable_days = max(1, base_days)
            grace_used_minutes = remaining_minutes
            estimated_overtime_minutes = 0
            estimated_overtime_hours = 0
            extra_day_from_overtime = False
        else:
            estimated_overtime_minutes = remaining_minutes - grace_minutes
            estimated_overtime_hours = int(math.ceil(estimated_overtime_minutes / 60))
            max_overtime_hours = max(0, int(policy.max_overtime_hours or 0))
            if max_overtime_hours and estimated_overtime_hours > max_overtime_hours:
                chargeable_days = max(1, base_days + 1)
                grace_used_minutes = 0
                estimated_overtime_minutes = 0
                estimated_overtime_hours = 0
                extra_day_from_overtime = True
            else:
                chargeable_days = max(1, base_days)
                grace_used_minutes = grace_minutes
                extra_day_from_overtime = False

    return {
        "pickup_datetime": start_dt.isoformat(),
        "return_datetime": end_dt.isoformat(),
        "duration_minutes": duration_minutes,
        "duration_hours": round(duration_minutes / 60, 2),
        "chargeable_days": chargeable_days,
        "remaining_minutes_after_full_days": remaining_minutes,
        "grace_minutes": max(0, int(policy.grace_minutes or 0)),
        "grace_used_minutes": grace_used_minutes,
        "estimated_overtime_minutes": estimated_overtime_minutes,
        "estimated_overtime_hours": estimated_overtime_hours,
        "extra_day_from_overtime": extra_day_from_overtime,
    }


def calculate_rental_pricing(
    unit: dict[str, Any],
    period: RentalPeriod,
    *,
    policy: RentalPricingPolicy | None = None,
) -> dict[str, Any]:
    policy = policy or RentalPricingPolicy()

    daily_price = _amount(unit.get("daily_price"))
    min_days = max(1, _amount(unit.get("min_days")) or 1)
    if daily_price <= 0:
        raise RentalPricingError("Rental price is not ready for online payment.")

    billing = _billing_breakdown(period, policy)
    chargeable_days = max(min_days, int(billing["chargeable_days"] or 1))
    min_days_applied = chargeable_days > int(billing["chargeable_days"] or 1)
    if min_days_applied:
        billing["estimated_overtime_minutes"] = 0
        billing["estimated_overtime_hours"] = 0
        billing["extra_day_from_overtime"] = False

    delivery_fee = _amount(unit.get("delivery_fee"))
    deposit_amount = _amount(unit.get("deposit_amount"))
    subtotal = daily_price * chargeable_days
    online_deposit = deposit_amount if policy.deposit_payable_online else 0

    overtime_hourly_rate = int(round(daily_price * float(policy.overtime_hourly_rate_percent or 0) / 100))
    estimated_overtime_hours = int(billing.get("estimated_overtime_hours") or 0)
    estimated_overtime_fee = estimated_overtime_hours * overtime_hourly_rate
    online_overtime = estimated_overtime_fee if policy.overtime_payable_online else 0

    payable_amount = subtotal + delivery_fee + online_deposit + online_overtime

    line_items = [
        {
            "id": "daily_rental",
            "label": f"Daily rental x {chargeable_days} day(s)",
            "amount": subtotal,
            "quantity": chargeable_days,
            "unit_price": daily_price,
            "payable_online": True,
        }
    ]
    if delivery_fee > 0:
        line_items.append(
            {
                "id": "delivery_fee",
                "label": "Delivery / retrieval fee",
                "amount": delivery_fee,
                "quantity": 1,
                "unit_price": delivery_fee,
                "payable_online": True,
            }
        )
    if deposit_amount > 0:
        line_items.append(
            {
                "id": "security_deposit",
                "label": "Refundable security deposit",
                "amount": deposit_amount,
                "quantity": 1,
                "unit_price": deposit_amount,
                "payable_online": policy.deposit_payable_online,
            }
        )
    if estimated_overtime_hours > 0:
        line_items.append(
            {
                "id": "estimated_overtime",
                "label": f"Estimated overtime x {estimated_overtime_hours} hour(s)",
                "amount": estimated_overtime_fee,
                "quantity": estimated_overtime_hours,
                "unit_price": overtime_hourly_rate,
                "payable_online": policy.overtime_payable_online,
                "settlement": "separate_at_return",
            }
        )

    return {
        "currency": "IDR",
        "billing_method": "24_hour_blocks_with_60_minute_grace",
        "daily_price": daily_price,
        "rental_days": chargeable_days,
        "selected_days": chargeable_days,
        "chargeable_days": chargeable_days,
        "min_days": min_days,
        "min_days_applied": min_days_applied,
        "duration_minutes": billing["duration_minutes"],
        "duration_hours": billing["duration_hours"],
        "pickup_datetime": billing["pickup_datetime"],
        "return_datetime": billing["return_datetime"],
        "grace_minutes": billing["grace_minutes"],
        "grace_used_minutes": billing["grace_used_minutes"],
        "estimated_overtime_minutes": billing["estimated_overtime_minutes"],
        "estimated_overtime_hours": estimated_overtime_hours,
        "overtime_hourly_rate_percent": policy.overtime_hourly_rate_percent,
        "overtime_hourly_rate": overtime_hourly_rate,
        "estimated_overtime_fee": estimated_overtime_fee,
        "overtime_payable_online": policy.overtime_payable_online,
        "overtime_billable_separately": not policy.overtime_payable_online,
        "extra_day_from_overtime": billing["extra_day_from_overtime"],
        "subtotal": subtotal,
        "delivery_fee": delivery_fee,
        "deposit_amount": deposit_amount,
        "deposit_payable_online": policy.deposit_payable_online,
        "deposit_payable_amount": online_deposit,
        "total_estimate": payable_amount,
        "payable_amount": payable_amount,
        "total": payable_amount,
        "final_amount": payable_amount,
        "amount": payable_amount,
        "line_items": line_items,
    }


def rental_payment_item_details(unit: dict[str, Any], pricing: dict[str, Any]) -> list[dict[str, Any]]:
    unit_slug = str(unit.get("slug") or "rental-unit").strip()[:40]
    unit_name = str(unit.get("name") or "Rental Unit").strip()
    rental_days_value = int(pricing.get("chargeable_days") or pricing.get("rental_days") or pricing.get("selected_days") or 1)
    payable_amount = _amount(pricing.get("payable_amount") or pricing.get("total_estimate"))
    return [
        {
            "id": f"rental-{unit_slug}"[:50],
            "name": f"Rental {unit_name} - {rental_days_value} day(s)"[:50],
            "price": payable_amount,
            "quantity": 1,
        }
    ]
