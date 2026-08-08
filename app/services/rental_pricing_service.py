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


AVAILABLE_ADD_ONS: dict[str, dict[str, Any]] = {
    "ldw_insurance": {
        "id": "ldw_insurance",
        "name": "Loss Damage Waiver (LDW) Protection",
        "type": "per_day",
        "price": 10,
        "currency": "USD",
        "description": "Zero-excess coverage against accidental damage & theft.",
    },
    "child_seat": {
        "id": "child_seat",
        "name": "Child Safety Seat",
        "type": "per_day",
        "price": 5,
        "currency": "USD",
        "description": "Certified baby/toddler car seat.",
    },
    "portable_wifi": {
        "id": "portable_wifi",
        "name": "Portable 4G WiFi Hotspot",
        "type": "per_day",
        "price": 4,
        "currency": "USD",
        "description": "Unlimited high-speed internet hotspot for the island.",
    },
    "extra_driver": {
        "id": "extra_driver",
        "name": "Additional Authorized Driver",
        "type": "per_rental",
        "price": 10,
        "currency": "USD",
        "description": "Authorize a second driver on the rental contract.",
    },
    "different_return": {
        "id": "different_return",
        "name": "Different Return Location Fee",
        "type": "per_rental",
        "price": 15,
        "currency": "USD",
        "description": "Drop off vehicle at a different hotel, villa, or airport.",
    },
}


def calculate_rental_pricing(
    unit: dict[str, Any],
    period: RentalPeriod,
    *,
    policy: RentalPricingPolicy | None = None,
    selected_add_ons: list[str] | dict[str, int] | None = None,
    payment_option: str = "pay_now",
    is_different_return: bool = False,
    delivery_fee: float | int | None = None,
    override_min_days: int | None = None,
) -> dict[str, Any]:
    policy = policy or RentalPricingPolicy()

    unit_min_days = max(1, _amount(unit.get("min_days")) or 1)
    min_days = max(unit_min_days, override_min_days or 1)

    daily_price = _amount(unit.get("daily_price"))
    if daily_price <= 0:
        raise RentalPricingError("Rental price is not ready for online payment.")

    billing = _billing_breakdown(period, policy)
    chargeable_days = max(min_days, int(billing["chargeable_days"] or 1))
    min_days_applied = chargeable_days > int(billing["chargeable_days"] or 1)
    if min_days_applied:
        billing["estimated_overtime_minutes"] = 0
        billing["estimated_overtime_hours"] = 0
        billing["extra_day_from_overtime"] = False

    effective_delivery_fee = _amount(delivery_fee if delivery_fee is not None else unit.get("delivery_fee"))
    deposit_amount = _amount(unit.get("deposit_amount")) or 100
    subtotal = daily_price * chargeable_days

    # Add-ons calculation
    add_ons_total = 0
    add_ons_breakdown: list[dict[str, Any]] = []
    
    parsed_add_ons: dict[str, int] = {}
    if isinstance(selected_add_ons, list):
        for item in selected_add_ons:
            if item in AVAILABLE_ADD_ONS:
                parsed_add_ons[item] = 1
    elif isinstance(selected_add_ons, dict):
        parsed_add_ons = selected_add_ons

    if is_different_return and "different_return" not in parsed_add_ons:
        parsed_add_ons["different_return"] = 1

    for add_on_id, qty in parsed_add_ons.items():
        if add_on_id in AVAILABLE_ADD_ONS and qty > 0:
            catalog = AVAILABLE_ADD_ONS[add_on_id]
            unit_fee = _amount(catalog["price"])
            if catalog["type"] == "per_day":
                item_total = unit_fee * qty * chargeable_days
                label = f"{catalog['name']} (${unit_fee}/day x {chargeable_days}d)"
            else:
                item_total = unit_fee * qty
                label = f"{catalog['name']} (${unit_fee})"
            
            add_ons_total += item_total
            add_ons_breakdown.append(
                {
                    "id": add_on_id,
                    "name": catalog["name"],
                    "unit_price": unit_fee,
                    "quantity": qty,
                    "type": catalog["type"],
                    "total_amount": item_total,
                    "label": label,
                }
            )

    # Pay Now online discount (5% discount on rental subtotal if paying online now)
    pay_now_discount = 0
    normalized_payment_option = "pay_now" if payment_option == "pay_now" else "pay_counter"
    if normalized_payment_option == "pay_now":
        pay_now_discount = int(round(subtotal * 0.05))

    net_rental_amount = subtotal - pay_now_discount + add_ons_total + effective_delivery_fee

    online_deposit = deposit_amount if policy.deposit_payable_online else 0

    overtime_hourly_rate = int(round(daily_price * float(policy.overtime_hourly_rate_percent or 0) / 100))
    estimated_overtime_hours = int(billing.get("estimated_overtime_hours") or 0)
    estimated_overtime_fee = estimated_overtime_hours * overtime_hourly_rate
    online_overtime = estimated_overtime_fee if policy.overtime_payable_online else 0

    total_estimate = net_rental_amount + deposit_amount
    payable_amount = net_rental_amount + online_deposit + online_overtime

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
    if pay_now_discount > 0:
        line_items.append(
            {
                "id": "pay_now_discount",
                "label": "Pay Now Online Discount (5% OFF)",
                "amount": -pay_now_discount,
                "quantity": 1,
                "unit_price": -pay_now_discount,
                "payable_online": True,
            }
        )
    for addon in add_ons_breakdown:
        line_items.append(
            {
                "id": f"addon_{addon['id']}",
                "label": addon["label"],
                "amount": addon["total_amount"],
                "quantity": addon["quantity"],
                "unit_price": addon["unit_price"],
                "payable_online": True,
            }
        )
    if effective_delivery_fee > 0:
        line_items.append(
            {
                "id": "delivery_fee",
                "label": "Delivery / retrieval fee",
                "amount": effective_delivery_fee,
                "quantity": 1,
                "unit_price": effective_delivery_fee,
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
        "add_ons_total": add_ons_total,
        "add_ons_breakdown": add_ons_breakdown,
        "pay_now_discount": pay_now_discount,
        "payment_option": normalized_payment_option,
        "net_rental_amount": net_rental_amount,
        "delivery_fee": effective_delivery_fee,
        "effective_delivery_fee": effective_delivery_fee,
        "deposit_amount": deposit_amount,
        "deposit_payable_online": policy.deposit_payable_online,
        "deposit_payable_amount": online_deposit,
        "total_estimate": total_estimate,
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
