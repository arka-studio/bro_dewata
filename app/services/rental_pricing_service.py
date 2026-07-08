from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.services.rental_availability_service import RentalPeriod, rental_days


class RentalPricingError(ValueError):
    pass


def _amount(value: Any) -> int:
    try:
        return int(round(float(value or 0)))
    except Exception:
        return 0


@dataclass(frozen=True)
class RentalPricingPolicy:
    include_return_day: bool = True
    deposit_payable_online: bool = False


def calculate_rental_pricing(
    unit: dict[str, Any],
    period: RentalPeriod,
    *,
    policy: RentalPricingPolicy | None = None,
) -> dict[str, Any]:
    policy = policy or RentalPricingPolicy()

    daily_price = _amount(unit.get("daily_price"))
    min_days = max(1, _amount(unit.get("min_days")) or 1)
    selected_days = rental_days(period, include_return_day=policy.include_return_day)

    if daily_price <= 0:
        raise RentalPricingError("Rental price is not ready for online payment.")
    if selected_days < min_days:
        raise RentalPricingError(f"Minimum rental requirement for this unit is {min_days} day(s).")

    delivery_fee = _amount(unit.get("delivery_fee"))
    deposit_amount = _amount(unit.get("deposit_amount"))
    subtotal = daily_price * selected_days
    online_deposit = deposit_amount if policy.deposit_payable_online else 0
    payable_amount = subtotal + delivery_fee + online_deposit

    return {
        "currency": "IDR",
        "daily_price": daily_price,
        "rental_days": selected_days,
        "selected_days": selected_days,
        "min_days": min_days,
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
        "line_items": [
            {
                "id": "daily_rental",
                "label": f"Daily rental x {selected_days} day(s)",
                "amount": subtotal,
                "quantity": selected_days,
                "unit_price": daily_price,
            },
            *(
                [
                    {
                        "id": "delivery_fee",
                        "label": "Delivery / retrieval fee",
                        "amount": delivery_fee,
                        "quantity": 1,
                        "unit_price": delivery_fee,
                    }
                ]
                if delivery_fee > 0
                else []
            ),
            *(
                [
                    {
                        "id": "security_deposit",
                        "label": "Refundable security deposit",
                        "amount": deposit_amount,
                        "quantity": 1,
                        "unit_price": deposit_amount,
                        "payable_online": policy.deposit_payable_online,
                    }
                ]
                if deposit_amount > 0
                else []
            ),
        ],
    }


def rental_payment_item_details(unit: dict[str, Any], pricing: dict[str, Any]) -> list[dict[str, Any]]:
    unit_slug = str(unit.get("slug") or "rental-unit").strip()[:40]
    unit_name = str(unit.get("name") or "Rental Unit").strip()
    rental_days_value = int(pricing.get("rental_days") or pricing.get("selected_days") or 1)
    payable_amount = _amount(pricing.get("payable_amount") or pricing.get("total_estimate"))
    return [
        {
            "id": f"rental-{unit_slug}"[:50],
            "name": f"Rental {unit_name} - {rental_days_value} day(s)"[:50],
            "price": payable_amount,
            "quantity": 1,
        }
    ]
