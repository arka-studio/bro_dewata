import pytest
from datetime import date
from app.routes.rental_routes import _rental_unit
from app.services.rental_availability_service import RentalPeriod, rental_blocked_dates


def test_rental_unit_category_formatting():
    product = {
        "name": "Standard 7-Seat (Avanza, Xenia)",
        "slug": "standard-7-seat-avanza-or-similar",
        "pricing": {
            "rental": {
                "daily_price": 69,
                "deposit_amount": 100
            }
        },
        "transport": {
            "unit_type": "MPV",
            "example_models": ["Toyota Avanza", "Daihatsu Xenia", "Suzuki Ertiga"],
            "fleet_quantity": 5,
            "specifications": {
                "passenger_capacity": 7,
                "luggage_capacity": 3
            }
        },
        "rental": {
            "unit_type": "mpv",
            "transmission": "automatic",
            "fuel": "petrol"
        }
    }

    tier_by_id = {}
    unit = _rental_unit(product, tier_by_id)

    assert unit["name"] == "Standard 7-Seat (Avanza, Xenia) or Similar"
    assert unit["daily_price"] == 69
    assert unit["deposit_amount"] == 100
    assert unit["fleet_quantity"] == 5
    assert unit["rental_type"] == "Self Drive"
    assert "Toyota Avanza" in unit["example_models"]
    assert "International Driving Permit (SIM International)" in unit["documents_required"]
    assert "Passport" in unit["documents_required"]


def test_rental_blocked_dates_calculation():
    period = RentalPeriod(start_date=date(2026, 8, 10), end_date=date(2026, 8, 12))
    blocked = rental_blocked_dates(period, include_return_day=True)
    assert blocked == ["2026-08-10", "2026-08-11", "2026-08-12"]
