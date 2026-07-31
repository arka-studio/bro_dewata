from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.services import property_image_request_service as service


def _property(**overrides):
    doc = {
        "_id": "property-id",
        "slug": "photo-spot-taman-merak",
        "nama_tempat": "Photo Spot Taman Merak",
        "alamat": {"alamat_lengkap": "Bali, Indonesia"},
        "images": [],
        "cover_url": "",
        "enrichment": {},
    }
    doc.update(overrides)
    return doc


def test_property_needs_image_request_for_missing_gallery():
    assert service.property_needs_image_request(_property()) is True


@pytest.mark.parametrize(
    "overrides",
    [
        {"images": ["https://cdn.example/image.webp"]},
        {"cover_url": "https://cdn.example/cover.webp"},
        {"mandatory_lock": True},
        {"enrichment": {"image_requested": True, "image_status": "pending"}},
        {"enrichment": {"image_status": "processing"}},
        {"alamat": {}},
    ],
)
def test_property_does_not_request_when_ineligible(overrides):
    assert service.property_needs_image_request(_property(**overrides)) is False


@pytest.mark.asyncio
async def test_enqueue_missing_property_images_uses_atomic_update(monkeypatch):
    captured = {}

    class Collection:
        async def update_one(self, query, update):
            captured["query"] = query
            captured["update"] = update
            return SimpleNamespace(modified_count=1)

    monkeypatch.setattr(service, "get_collection", lambda _name: Collection())

    assert await service.enqueue_missing_property_images(_property()) is True
    assert captured["query"]["_id"] == "property-id"
    assert captured["update"]["$set"]["enrichment.image_status"] == "pending"
    assert (
        captured["update"]["$set"]["enrichment.image_requested_by"]
        == "public_missing_image"
    )
