import pytest
from fastapi import HTTPException

from app.routes import master_data
from app.routes.master_tier_rental_routes import _parse_capacity, _tier_pricing
from app.services.airport_transfer_pricing import resolve_tier_capacity


def test_default_tier_seeds_include_capacity():
    tiers = {tier["id"]: tier for tier in master_data._DEFAULT_TIERS}

    assert tiers["standard"]["capacity"] == {"max_pax": 4, "max_luggage": 2}
    assert tiers["premium"]["capacity"] == {"max_pax": 6, "max_luggage": 4}
    assert tiers["luxury"]["capacity"] == {"max_pax": 4, "max_luggage": 3}


def test_parse_capacity_accepts_valid_whole_numbers():
    assert _parse_capacity("1", "Maximum passengers", 1) == 1
    assert _parse_capacity("0", "Maximum luggage", 0) == 0
    assert _parse_capacity(12, "Maximum passengers", 1) == 12


@pytest.mark.parametrize("value", ["", "4.5", "abc", None, "-1", "51"])
def test_parse_capacity_rejects_invalid_values(value):
    with pytest.raises(HTTPException) as exc_info:
        _parse_capacity(value, "Maximum luggage", 0)

    assert exc_info.value.status_code == 422


def test_tier_pricing_preserves_existing_rental_when_adminlte_form_omits_it():
    existing = {
        "currency": "IDR",
        "rental": {
            "daily_price": 650000.0,
            "min_days": 2,
            "deposit_amount": 500000.0,
            "delivery_fee": 100000.0,
        },
        "partner_markup": {"percent": 10},
    }

    pricing = _tier_pricing(
        "IDR",
        "100000",
        "9000",
        "200000",
        "500000",
        "750000",
        "50000",
        None,
        None,
        None,
        None,
        existing_pricing=existing,
    )

    assert pricing["rental"] == existing["rental"]
    assert pricing["partner_markup"] == {"percent": 10}
    assert pricing["distance"]["price_per_km"] == 9000.0


def test_resolve_tier_capacity_prefers_stored_values():
    capacity, source = resolve_tier_capacity(
        {"id": "premium", "capacity": {"max_pax": "7", "max_luggage": "5"}}
    )

    assert capacity == {"max_pax": 7, "max_luggage": 5}
    assert source == "stored"


def test_resolve_tier_capacity_uses_legacy_mapping_for_known_tier():
    capacity, source = resolve_tier_capacity({"id": "standard"})

    assert capacity == {"max_pax": 4, "max_luggage": 2}
    assert source == "legacy"


def test_resolve_tier_capacity_uses_emergency_default_for_unknown_tier():
    capacity, source = resolve_tier_capacity({"id": "minibus"})

    assert capacity == {"max_pax": 4, "max_luggage": 2}
    assert source == "default"
