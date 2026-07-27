from copy import deepcopy
from pathlib import Path

import pytest

from app.services import airport_transfer_partner_takeover as takeover
from app.services.google_maps_cache import encode_polyline


class FakeCursor:
    def __init__(self, documents):
        self.documents = deepcopy(documents)

    async def to_list(self, length):
        return self.documents[:length]


class FakeCollection:
    def __init__(self, documents):
        self.documents = documents
        self.last_query = None
        self.last_projection = None

    def find(self, query, projection):
        self.last_query = deepcopy(query)
        self.last_projection = deepcopy(projection)
        return FakeCursor(self.documents)


def route_polyline() -> str:
    return encode_polyline(
        [
            (-8.7481, 115.1672),
            (-8.6900, 115.1900),
            (-8.6335, 115.2589),
            (-8.5602, 115.2613),
        ]
    )


def tier_two_partner(slug: str, priority: int, longitude: float) -> dict:
    return {
        "slug": slug,
        "nama_tempat": slug.replace("-", " ").title(),
        "tipe_produk": "restaurant",
        "status": "published",
        "is_published": True,
        "location": {"type": "Point", "coordinates": [longitude, -8.6335]},
        "alamat": {"alamat_lengkap": "Gianyar, Bali"},
        "source": {
            "place_id": f"place-{slug}",
            "rating": 4.5,
            "user_ratings_total": 200,
            "business_status": "OPERATIONAL",
        },
        "partner_visibility": {
            "is_partner": True,
            "airport_transfer": {
                "enabled": True,
                "tier": 2,
                "priority": priority,
            },
        },
    }


@pytest.mark.asyncio
async def test_tier_two_returns_exactly_one_highest_priority_partner(monkeypatch):
    collection = FakeCollection(
        [
            tier_two_partner("lower-priority", 10, 115.2588),
            tier_two_partner("uc-restaurant-bali", 100, 115.2589),
        ]
    )
    monkeypatch.setattr(takeover, "get_collection", lambda name: collection)

    result = await takeover.find_takeover_partner_for_route(
        encoded_polyline=route_polyline(),
        category="restaurant",
    )

    assert result is not None
    assert result["partner_slug"] == "uc-restaurant-bali"
    assert result["partner_tier"] == 2
    assert result["is_route_takeover"] is True
    assert result["takeover_mode"] == "exclusive"
    assert collection.last_query["partner_visibility.airport_transfer.tier"] == {
        "$in": [2, "2"]
    }


@pytest.mark.asyncio
async def test_no_eligible_tier_two_returns_none(monkeypatch):
    collection = FakeCollection([])
    monkeypatch.setattr(takeover, "get_collection", lambda name: collection)

    result = await takeover.find_takeover_partner_for_route(
        encoded_polyline=route_polyline(),
        category="restaurant",
    )

    assert result is None


def test_overlay_replaces_category_with_only_takeover_partner():
    overlay_source = Path("app/routes/airport_transfer_partner_stops_patch.py").read_text(
        encoding="utf-8"
    )
    card_template = Path(
        "app/templates/partials/transportation/_stop_cards.html"
    ).read_text(encoding="utf-8")

    assert "optional_stops[category] = [takeover_partner]" in overlay_source
    assert "continue" in overlay_source
    assert "Exclusive Route Partner" in card_template
    assert "Featured exclusively for this route." in card_template
