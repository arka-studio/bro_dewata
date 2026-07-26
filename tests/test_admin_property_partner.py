from copy import deepcopy
from pathlib import Path

import pytest
from fastapi import HTTPException

from app.routes import admin_property_partner_routes as partner_routes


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


@pytest.mark.asyncio
async def test_partner_activation_keeps_listing_status_independent(monkeypatch):
    collection = FakeCollection(
        {
            "slug": "example-cafe",
            "is_published": False,
            "location": {"type": "Point", "coordinates": [115.14, -8.65]},
            "source": {"business_status": "OPERATIONAL", "place_id": "place-1"},
        }
    )
    monkeypatch.setattr(partner_routes, "get_collection", lambda name: collection)

    result = await partner_routes.update_property_partner_status(
        DummyRequest({"is_partner": True}),
        "example-cafe",
        {"email": "admin@brodewata.com"},
    )

    assert result["is_partner"] is True
    assert collection.document["is_published"] is False
    assert collection.document["partner_visibility"]["is_partner"] is True
    assert collection.document["partner_visibility"]["updated_by"] == "admin@brodewata.com"
    assert "is_published" not in collection.last_update["$set"]


@pytest.mark.asyncio
async def test_partner_activation_requires_coordinates(monkeypatch):
    collection = FakeCollection(
        {
            "slug": "no-coordinate",
            "is_published": True,
            "source": {"business_status": "OPERATIONAL"},
        }
    )
    monkeypatch.setattr(partner_routes, "get_collection", lambda name: collection)

    with pytest.raises(HTTPException) as exc_info:
        await partner_routes.update_property_partner_status(
            DummyRequest({"is_partner": True}),
            "no-coordinate",
            {"email": "admin@brodewata.com"},
        )

    assert exc_info.value.status_code == 422
    assert "Koordinat" in str(exc_info.value.detail)


@pytest.mark.asyncio
async def test_partner_activation_rejects_closed_business(monkeypatch):
    collection = FakeCollection(
        {
            "slug": "closed-cafe",
            "location": {"type": "Point", "coordinates": [115.14, -8.65]},
            "source": {"business_status": "CLOSED_PERMANENTLY"},
        }
    )
    monkeypatch.setattr(partner_routes, "get_collection", lambda name: collection)

    with pytest.raises(HTTPException) as exc_info:
        await partner_routes.update_property_partner_status(
            DummyRequest({"is_partner": True}),
            "closed-cafe",
            {"email": "admin@brodewata.com"},
        )

    assert exc_info.value.status_code == 422
    assert "tutup permanen" in str(exc_info.value.detail)


@pytest.mark.asyncio
async def test_partner_deactivation_preserves_existing_partner_data(monkeypatch):
    collection = FakeCollection(
        {
            "slug": "partner-cafe",
            "is_published": True,
            "partner_visibility": {
                "is_partner": True,
                "offer": {"title": "Free welcome drink"},
            },
        }
    )
    monkeypatch.setattr(partner_routes, "get_collection", lambda name: collection)

    result = await partner_routes.update_property_partner_status(
        DummyRequest({"is_partner": False}),
        "partner-cafe",
        {"uid": "admin-1"},
    )

    assert result["is_partner"] is False
    assert collection.document["partner_visibility"]["offer"]["title"] == "Free welcome drink"
    assert collection.document["is_published"] is True
    assert collection.document["partner_visibility"]["deactivated_at"] is not None


def test_partner_routes_and_active_admin_ui_are_registered():
    route_methods = {
        (route.path, method)
        for route in partner_routes.router.routes
        for method in (getattr(route, "methods", None) or set())
    }
    assert ("/api/admin/properties/{slug}/partner", "PATCH") in route_methods

    active_edit_template = Path("app/templates/admin/destinations/edit.html").read_text(encoding="utf-8")
    partner_script = Path("static/js/admin_property_partner.js").read_text(encoding="utf-8")
    routes_init = Path("app/routes/__init__.py").read_text(encoding="utf-8")

    assert 'id="partner-toggle"' in active_edit_template
    assert "Kemitraan Bro Dewata" in active_edit_template
    assert "/static/js/admin_property_partner.js" in active_edit_template
    assert "/api/admin/properties/${encodeURIComponent(slug)}/partner" in partner_script
    assert "_admin_property_partner_routes.router.routes" in routes_init
