from __future__ import annotations

from app.routes.airport_transfer_partner_stops_patch import (
    _attach_partner_detail_urls,
    _build_partner_detail_url,
)


def test_builds_restaurant_partner_detail_url():
    assert (
        _build_partner_detail_url("restaurant", "uc-restaurant-bali")
        == "/destinations/restaurant/uc-restaurant-bali"
    )


def test_maps_coffee_stop_category_to_public_cafe_category():
    assert (
        _build_partner_detail_url("coffee_shop", "sample-cafe")
        == "/destinations/cafe/sample-cafe"
    )


def test_rejects_unsafe_partner_slug():
    assert _build_partner_detail_url("restaurant", "https://evil.example") is None
    assert _build_partner_detail_url("restaurant", "../admin") is None


def test_attaches_links_only_to_partner_results():
    stops = [
        {
            "is_partner": True,
            "partner_slug": "uc-restaurant-bali",
            "name": "UC Restaurant Bali",
        },
        {
            "is_partner": False,
            "partner_slug": "organic-result",
            "name": "Organic Result",
        },
    ]

    _attach_partner_detail_urls(stops, "restaurant")

    assert stops[0]["partner_url"] == "/destinations/restaurant/uc-restaurant-bali"
    assert "partner_url" not in stops[1]
