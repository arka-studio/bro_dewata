from __future__ import annotations

from copy import deepcopy

import pytest

from app.services import airport_transfer_partner_stops as partner_stops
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


def _route_polyline() -> str:
    return encode_polyline(
        [
            (-8.7481, 115.1672),
            (-8.6900, 115.1900),
            (-8.6300, 115.2200),
            (-8.5700, 115.2500),
            (-8.5200, 115.2700),
        ]
    )


def _partner_document(**overrides):
    document = {
        "slug": "uc-restaurant-bali",
        "nama_tempat": "UC Restaurant Bali",
        "tipe_produk": "restaurant",
        "status": "published",
        "is_published": True,
        "location": {"type": "Point", "coordinates": [115.2210, -8.6300]},
        "alamat": {"alamat_lengkap": "Batubulan, Gianyar, Bali"},
        "source": {
            "place_id": "partner-place-id",
            "rating": 4.6,
            "user_ratings_total": 180,
            "business_status": "OPERATIONAL",
        },
        "partner_visibility": {
            "is_partner": True,
            "airport_transfer": {"enabled": True, "priority": 100},
        },
    }
    document.update(overrides)
    return document


def test_merge_without_partner_preserves_existing_google_results():
    google_results = [{"place_id": "google-1", "name": "Organic Restaurant"}]

    merged = partner_stops.merge_partner_and_google_stops([], google_results)

    assert merged is google_results


def test_merge_prioritizes_partner_and_removes_google_duplicate():
    partner = {
        "place_id": "same-place",
        "name": "UC Restaurant Bali",
        "is_partner": True,
    }
    google_results = [
        {"place_id": "same-place", "name": "UC Restaurant Bali"},
        {"place_id": "google-2", "name": "Organic Restaurant"},
    ]

    merged = partner_stops.merge_partner_and_google_stops([partner], google_results)

    assert [item["place_id"] for item in merged] == ["same-place", "google-2"]
    assert merged[0]["is_partner"] is True


@pytest.mark.asyncio
async def test_restaurant_partner_is_returned_for_matching_route_and_category(monkeypatch):
    collection = FakeCollection([_partner_document()])
    monkeypatch.setattr(partner_stops, "get_collection", lambda name: collection)

    result = await partner_stops.find_partner_stops_for_route(
        encoded_polyline=_route_polyline(),
        category="restaurant",
    )

    assert len(result) == 1
    assert result[0]["name"] == "UC Restaurant Bali"
    assert result[0]["category"] == "restaurant"
    assert result[0]["is_partner"] is True
    assert result[0]["partner_slug"] == "uc-restaurant-bali"
    assert result[0]["distance_from_route_m"] < 2_000
    assert collection.last_query["tipe_produk"] == {"$in": ["restaurant"]}


@pytest.mark.asyncio
async def test_explicitly_published_partner_ignores_stale_legacy_draft_status(monkeypatch):
    collection = FakeCollection([_partner_document(status="draft", is_published=True)])
    monkeypatch.setattr(partner_stops, "get_collection", lambda name: collection)

    result = await partner_stops.find_partner_stops_for_route(
        encoded_polyline=_route_polyline(),
        category="restaurant",
    )

    assert len(result) == 1
    assert result[0]["partner_slug"] == "uc-restaurant-bali"


@pytest.mark.asyncio
async def test_legacy_draft_without_explicit_publication_is_rejected(monkeypatch):
    document = _partner_document(status="draft")
    document.pop("is_published")
    collection = FakeCollection([document])
    monkeypatch.setattr(partner_stops, "get_collection", lambda name: collection)

    result = await partner_stops.find_partner_stops_for_route(
        encoded_polyline=_route_polyline(),
        category="restaurant",
    )

    assert result == []


@pytest.mark.asyncio
async def test_partner_does_not_leak_into_another_stop_category(monkeypatch):
    collection = FakeCollection([_partner_document()])
    monkeypatch.setattr(partner_stops, "get_collection", lambda name: collection)

    result = await partner_stops.find_partner_stops_for_route(
        encoded_polyline=_route_polyline(),
        category="coffee_shop",
    )

    assert result == []


@pytest.mark.asyncio
async def test_no_eligible_partner_keeps_overlay_empty(monkeypatch):
    collection = FakeCollection(
        [
            _partner_document(source={"place_id": "partner-place-id", "rating": 3.8}),
            _partner_document(
                slug="closed-partner",
                source={
                    "place_id": "closed-place-id",
                    "rating": 4.8,
                    "business_status": "CLOSED_PERMANENTLY",
                },
            ),
        ]
    )
    monkeypatch.setattr(partner_stops, "get_collection", lambda name: collection)

    result = await partner_stops.find_partner_stops_for_route(
        encoded_polyline=_route_polyline(),
        category="restaurant",
    )

    assert result == []
