from __future__ import annotations

import pytest

from app.routes import airport_transfer_partner_stops_patch as overlay
from app.services import airport_transfer_partner_reroute as reroute


def _partner(**overrides):
    doc = {
        "slug": "uc-restaurant-bali",
        "nama_tempat": "UC Restaurant Bali",
        "tipe_produk": "restaurant",
        "is_published": True,
        "location": {"coordinates": [115.2588, -8.6335]},
        "source": {"place_id": "partner-place", "rating": 4.4},
        "partner_visibility": {
            "is_partner": True,
            "airport_transfer": {"enabled": True, "tier": 1, "priority": 100},
        },
    }
    doc.update(overrides)
    return doc


def test_candidate_supports_tier_one_and_tier_two():
    assert reroute._candidate(_partner())["partner_tier"] == 1
    tier_two = _partner(
        partner_visibility={
            "is_partner": True,
            "airport_transfer": {"enabled": True, "tier": 2, "priority": 100},
        }
    )
    assert reroute._candidate(tier_two)["partner_tier"] == 2


@pytest.mark.asyncio
async def test_reroute_accepts_partner_inside_both_detour_limits(monkeypatch):
    monkeypatch.setattr(
        reroute,
        "get_auto_reroute_candidates",
        lambda: _async_value([reroute._candidate(_partner())]),
    )

    async def resolver(**_kwargs):
        return {"distance_meters": 35_000, "duration_seconds": 3_400}, "miss"

    selected = await reroute.choose_auto_partner_reroute(
        base_route={"distance_meters": 30_000, "duration_seconds": 2_600},
        pickup_place_id="airport",
        pickup_name="Airport",
        destination_place_id="lodtunduh",
        destination_name="Lodtunduh",
        route_resolver=resolver,
    )

    assert selected is not None
    partner, route = selected
    assert partner["place_id"] == "partner-place"
    assert partner["distance_delta_meters"] == 5_000
    assert partner["duration_delta_seconds"] == 800
    assert route["distance_meters"] == 35_000


@pytest.mark.asyncio
async def test_reroute_rejects_partner_over_either_limit(monkeypatch):
    candidates = [reroute._candidate(_partner())]
    monkeypatch.setattr(reroute, "get_auto_reroute_candidates", lambda: _async_value(candidates))

    async def resolver(**_kwargs):
        return {"distance_meters": 37_000, "duration_seconds": 3_501}, "miss"

    selected = await reroute.choose_auto_partner_reroute(
        base_route={"distance_meters": 30_000, "duration_seconds": 2_600},
        pickup_place_id="airport",
        pickup_name="Airport",
        destination_place_id="lodtunduh",
        destination_name="Lodtunduh",
        route_resolver=resolver,
    )
    assert selected is None


async def _async_value(value):
    return value


def test_result_page_syncs_automatic_partner_into_selected_stops():
    source = open(
        "app/templates/public/airport_transfer_result.html",
        encoding="utf-8",
    ).read()
    assert "window.searchResponse.auto_selected_stop_place_ids || []" in source
    assert 'sessionStorage.setItem("last_search_payload"' in source


@pytest.mark.asyncio
async def test_overlay_applies_rerouted_metrics_and_reprices(monkeypatch):
    tier = {
        "id": "standard",
        "pricing": {
            "currency": "IDR",
            "distance": {
                "base_price": 100_000,
                "price_per_km": 9_000,
                "min_charge": 200_000,
            },
        },
    }

    async def active_tiers():
        return [tier]

    monkeypatch.setattr(
        overlay.AirportTransferPricingService,
        "get_active_tiers",
        active_tiers,
    )
    result = {
        "route": {"distance_meters": 30_000, "duration_seconds": 5_000},
        "vehicle_options": [{"id": "standard", "price": 1}],
        "recommended_tier": {"id": "standard", "price": 1},
        "price_breakdown": {},
    }
    partner = {
        "place_id": "partner-place",
        "partner_slug": "uc-restaurant-bali",
        "category": "restaurant",
    }
    rerouted = {
        "route_hash": "rerouted",
        "distance_meters": 31_577,
        "distance_text": "31.6 km",
        "duration_seconds": 5_164,
        "duration_text": "1h 26m",
        "encoded_polyline": "polyline",
        "legs": [{"leg": 1}],
    }

    await overlay._apply_auto_reroute(result, partner, rerouted)

    assert result["route"]["route_hash"] == "rerouted"
    assert result["route"]["distance_meters"] == 31_577
    assert result["vehicle_options"][0]["price"] > 1
    assert result["recommended_tier"]["price"] == result["vehicle_options"][0]["price"]
    assert result["auto_selected_stop_place_ids"] == ["partner-place"]
