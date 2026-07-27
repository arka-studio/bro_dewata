from copy import deepcopy
from pathlib import Path

import pytest
from fastapi import HTTPException

from app.routes import admin_property_airport_transfer_partner_routes as airport_routes


class DummyRequest:
    def __init__(self, payload):
        self.payload = payload

    async def json(self):
        return self.payload


class FakeCollection:
    def __init__(self, document):
        self.document = deepcopy(document)
        self.last_update = None

    async def find_one(self, query):
        if self.document and self.document.get("slug") == query.get("slug"):
            return deepcopy(self.document)
        return None

    async def update_one(self, query, update):
        self.last_update = deepcopy(update)
        for dotted_path, value in update.get("$set", {}).items():
            target = self.document
            parts = dotted_path.split(".")
            for part in parts[:-1]:
                target = target.setdefault(part, {})
            target[parts[-1]] = value


def valid_property():
    return {
        "slug": "uc-restaurant-bali",
        "nama_tempat": "UC Restaurant Bali",
        "tipe_produk": "restaurant",
        "is_published": True,
        "location": {"type": "Point", "coordinates": [115.2588776, -8.6335471]},
        "source": {
            "place_id": "ChIJ-partner",
            "rating": 4.4,
            "business_status": "OPERATIONAL",
        },
        "partner_visibility": {
            "is_partner": True,
            "offer": {"title": "Existing offer must remain"},
        },
    }


@pytest.mark.asyncio
async def test_saves_tier_two_without_removing_existing_partner_data(monkeypatch):
    collection = FakeCollection(valid_property())
    monkeypatch.setattr(airport_routes, "get_collection", lambda name: collection)

    result = await airport_routes.update_property_airport_transfer_partner(
        DummyRequest({"enabled": True, "tier": 2, "priority": 100}),
        "uc-restaurant-bali",
        {"email": "admin@brodewata.com"},
    )

    assert result["airport_transfer"]["enabled"] is True
    assert result["airport_transfer"]["tier"] == 2
    assert result["airport_transfer"]["priority"] == 100
    assert collection.document["partner_visibility"]["offer"]["title"] == "Existing offer must remain"
    assert collection.document["partner_visibility"]["is_partner"] is True
    assert collection.document["is_published"] is True


@pytest.mark.asyncio
async def test_cannot_enable_airport_transfer_before_global_partnership(monkeypatch):
    document = valid_property()
    document["partner_visibility"]["is_partner"] = False
    collection = FakeCollection(document)
    monkeypatch.setattr(airport_routes, "get_collection", lambda name: collection)

    with pytest.raises(HTTPException) as exc_info:
        await airport_routes.update_property_airport_transfer_partner(
            DummyRequest({"enabled": True, "tier": 1, "priority": 0}),
            "uc-restaurant-bali",
            {"uid": "admin-1"},
        )

    assert exc_info.value.status_code == 422
    assert "Kemitraan Bro Dewata" in str(exc_info.value.detail)


@pytest.mark.asyncio
async def test_airport_transfer_requires_published_place_id_and_rating(monkeypatch):
    document = valid_property()
    document["is_published"] = False
    collection = FakeCollection(document)
    monkeypatch.setattr(airport_routes, "get_collection", lambda name: collection)

    with pytest.raises(HTTPException) as exc_info:
        await airport_routes.update_property_airport_transfer_partner(
            DummyRequest({"enabled": True, "tier": 2, "priority": 10}),
            "uc-restaurant-bali",
            {"uid": "admin-1"},
        )
    assert "published" in str(exc_info.value.detail)

    document = valid_property()
    document["source"]["place_id"] = ""
    collection = FakeCollection(document)
    monkeypatch.setattr(airport_routes, "get_collection", lambda name: collection)
    with pytest.raises(HTTPException) as exc_info:
        await airport_routes.update_property_airport_transfer_partner(
            DummyRequest({"enabled": True, "tier": 2, "priority": 10}),
            "uc-restaurant-bali",
            {"uid": "admin-1"},
        )
    assert "Google Place ID" in str(exc_info.value.detail)

    document = valid_property()
    document["source"]["rating"] = 3.9
    collection = FakeCollection(document)
    monkeypatch.setattr(airport_routes, "get_collection", lambda name: collection)
    with pytest.raises(HTTPException) as exc_info:
        await airport_routes.update_property_airport_transfer_partner(
            DummyRequest({"enabled": True, "tier": 2, "priority": 10}),
            "uc-restaurant-bali",
            {"uid": "admin-1"},
        )
    assert "Rating minimal" in str(exc_info.value.detail)


def test_admin_card_is_below_global_partnership_and_route_is_registered():
    template = Path("app/templates/admin/destinations/edit.html").read_text(encoding="utf-8")
    script = Path("static/js/admin_property_airport_transfer_partner.js").read_text(encoding="utf-8")
    routes_init = Path("app/routes/__init__.py").read_text(encoding="utf-8")

    global_card = template.index("Kemitraan Bro Dewata")
    airport_card = template.index("Airport Transfer Partnership")
    management_card = template.index("<h3 class=\"card-title\">Management</h3>")

    assert global_card < airport_card < management_card
    assert 'id="airport-transfer-tier-1"' in template
    assert 'id="airport-transfer-tier-2"' in template
    assert "Exclusive Category Takeover" in template
    assert "/static/js/admin_property_airport_transfer_partner.js" in template
    assert "/partner/airport-transfer" in script
    assert "_admin_property_airport_transfer_partner_routes.router.routes" in routes_init

    route_methods = {
        (route.path, method)
        for route in airport_routes.router.routes
        for method in (getattr(route, "methods", None) or set())
    }
    assert (
        "/api/admin/properties/{slug}/partner/airport-transfer",
        "PATCH",
    ) in route_methods
