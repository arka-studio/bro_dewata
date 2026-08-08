import pytest
from datetime import date
from app.services.rental_availability_service import RentalPeriod
from app.services.rental_pricing_service import (
    calculate_rental_pricing,
    AVAILABLE_ADD_ONS,
    RentalPricingPolicy,
)

def test_avis_add_ons_catalog():
    assert "ldw_insurance" in AVAILABLE_ADD_ONS
    assert "child_seat" in AVAILABLE_ADD_ONS
    assert "portable_wifi" in AVAILABLE_ADD_ONS
    assert AVAILABLE_ADD_ONS["ldw_insurance"]["price"] == 10

def test_pay_now_discount_and_add_ons():
    unit = {
        "daily_price": 69,  # Standard 7-Seat $69
        "deposit_amount": 100,
        "delivery_fee": 0,
        "min_days": 1,
    }
    period = RentalPeriod(
        start_date=date(2026, 8, 10),
        end_date=date(2026, 8, 12),
        start_time="09:00",
        end_time="09:00",
    )
    
    # 2 days sewa @ $69 = $138 subtotal
    # Pay Now discount 5% = $7 (round of 138 * 0.05 = 6.9 -> 7)
    # Add-on: LDW insurance ($10/day x 2 days = $20)
    pricing = calculate_rental_pricing(
        unit,
        period,
        selected_add_ons=["ldw_insurance"],
        payment_option="pay_now",
    )

    assert pricing["subtotal"] == 138
    assert pricing["pay_now_discount"] == 7
    assert pricing["add_ons_total"] == 20
    assert pricing["net_rental_amount"] == 138 - 7 + 20  # 151
    assert pricing["deposit_amount"] == 100

def test_pay_at_counter_option():
    unit = {
        "daily_price": 69,
        "deposit_amount": 100,
        "delivery_fee": 0,
        "min_days": 1,
    }
    period = RentalPeriod(
        start_date=date(2026, 8, 10),
        end_date=date(2026, 8, 11),
        start_time="09:00",
        end_time="09:00",
    )
    
    # 1 day sewa @ $69
    # Pay Counter -> 0 discount
    pricing = calculate_rental_pricing(
        unit,
        period,
        payment_option="pay_counter",
    )

    assert pricing["pay_now_discount"] == 0
    assert pricing["subtotal"] == 69
    assert pricing["net_rental_amount"] == 69
