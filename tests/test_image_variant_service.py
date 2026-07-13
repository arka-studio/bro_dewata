from __future__ import annotations

import io

import pytest
from PIL import Image

from app.core.config import settings
from app.routes import public_destination_detail_gallery_patch as detail_patch
from app.routes import public_destination_image_variant_patch as variant_patch
from app.routes import public_destinations
from app.services import image_variant_service as service


def _webp_bytes(width: int, height: int) -> bytes:
    image = Image.new("RGB", (width, height), (30, 140, 80))
    try:
        output = io.BytesIO()
        image.save(output, "WEBP", quality=85)
        return output.getvalue()
    finally:
        image.close()


def _variant_doc() -> dict:
    return {
        "images": [
            "https://cdn.brodewata.com/place/1.webp",
            "https://cdn.brodewata.com/place/2.webp",
        ],
        "enrichment": {
            "image_items": [
                {
                    "url": "https://cdn.brodewata.com/place/1.webp",
                    "r2_key": "place/1.webp",
                    "position": 1,
                    "width": 1920,
                    "height": 1440,
                    "variant_status": "completed",
                    "variants_version": 1,
                    "variants": {
                        "480": {
                            "url": "https://cdn.brodewata.com/place/variants/v1/1-480.webp",
                            "width": 480,
                            "height": 360,
                        },
                        "768": {
                            "url": "https://cdn.brodewata.com/place/variants/v1/1-768.webp",
                            "width": 768,
                            "height": 576,
                        },
                        "1280": {
                            "url": "https://cdn.brodewata.com/place/variants/v1/1-1280.webp",
                            "width": 1280,
                            "height": 960,
                        },
                    },
                },
                {
                    "url": "https://cdn.brodewata.com/place/2.webp",
                    "r2_key": "place/2.webp",
                    "position": 2,
                    "width": 1200,
                    "height": 900,
                },
            ]
        },
    }


def test_variant_key_keeps_original_and_uses_versioned_directory():
    key = service._variant_key(
        "bro_dewata/pemulan-bali-farm-cooking-school-ubud/1.webp",
        768,
        1,
    )

    assert key == (
        "bro_dewata/pemulan-bali-farm-cooking-school-ubud/"
        "variants/v1/1-768.webp"
    )


def test_prepare_and_resize_webp_preserves_aspect_ratio(monkeypatch):
    monkeypatch.setattr(settings, "IMAGE_VARIANT_MIN_WIDTH", 320)
    monkeypatch.setattr(settings, "IMAGE_VARIANT_MIN_HEIGHT", 240)
    source = _webp_bytes(1600, 1200)

    image, width, height = service._prepare_rgb_image(source)
    try:
        variant, resized_width, resized_height = service._generate_variant_bytes(image, 480)
    finally:
        image.close()

    assert (width, height) == (1600, 1200)
    assert (resized_width, resized_height) == (480, 360)
    assert len(variant) > 0
    with Image.open(io.BytesIO(variant)) as generated:
        assert generated.format == "WEBP"
        assert generated.size == (480, 360)


def test_small_or_extreme_image_is_rejected(monkeypatch):
    monkeypatch.setattr(settings, "IMAGE_VARIANT_MIN_WIDTH", 320)
    monkeypatch.setattr(settings, "IMAGE_VARIANT_MIN_HEIGHT", 240)
    monkeypatch.setattr(settings, "IMAGE_VARIANT_MIN_ASPECT_RATIO", 0.4)
    monkeypatch.setattr(settings, "IMAGE_VARIANT_MAX_ASPECT_RATIO", 2.8)

    with pytest.raises(ValueError, match="width_too_small"):
        service._prepare_rgb_image(_webp_bytes(200, 300))

    with pytest.raises(ValueError, match="invalid_aspect_ratio"):
        service._prepare_rgb_image(_webp_bytes(1200, 300))


def test_mocked_r2_worker_generates_versioned_hero_variants(monkeypatch):
    source = _webp_bytes(1600, 1200)

    class Body:
        def read(self):
            return source

    class FakeR2:
        def __init__(self):
            self.uploads = []

        def head_object(self, **_kwargs):
            return {"ContentLength": len(source), "ETag": '"source-etag"'}

        def get_object(self, **_kwargs):
            return {"Body": Body()}

        def put_object(self, **kwargs):
            self.uploads.append(kwargs)

    fake = FakeR2()
    monkeypatch.setattr(service, "create_r2_client", lambda: fake)
    monkeypatch.setattr(
        service,
        "public_url_for_key",
        lambda key: f"https://cdn.brodewata.com/{key}",
    )
    monkeypatch.setattr(settings, "R2_BUCKET", "test-bucket")
    monkeypatch.setattr(settings, "IMAGE_VARIANT_MIN_WIDTH", 320)
    monkeypatch.setattr(settings, "IMAGE_VARIANT_MIN_HEIGHT", 240)
    monkeypatch.setattr(settings, "IMAGE_VARIANT_MAX_SOURCE_BYTES", 15 * 1024 * 1024)
    monkeypatch.setattr(settings, "IMAGE_VARIANT_MAX_PIXELS", 20_000_000)

    result = service._process_image_item_sync(
        {
            "url": "https://cdn.brodewata.com/bro_dewata/place/1.webp",
            "r2_key": "bro_dewata/place/1.webp",
            "position": 1,
        },
        1,
    )

    assert result["variant_status"] == "completed"
    assert result["source_etag"] == "source-etag"
    assert set(result["variants"]) == {"480", "768", "1280"}
    assert len(fake.uploads) == 3
    uploaded_keys = {upload["Key"] for upload in fake.uploads}
    assert "bro_dewata/place/variants/v1/1-480.webp" in uploaded_keys
    assert "bro_dewata/place/variants/v1/1-768.webp" in uploaded_keys
    assert "bro_dewata/place/variants/v1/1-1280.webp" in uploaded_keys
    assert all(
        upload["CacheControl"] == "public, max-age=31536000, immutable"
        for upload in fake.uploads
    )


def test_normalized_items_clear_stale_variants_without_duplicate(monkeypatch):
    monkeypatch.setattr(settings, "R2_PUBLIC_BASE_URL", "https://cdn.brodewata.com")
    doc = {
        "images": ["https://cdn.brodewata.com/bro_dewata/place/new.webp"],
        "enrichment": {
            "image_items": [
                {
                    "url": "https://cdn.brodewata.com/bro_dewata/place/old.webp",
                    "r2_key": "bro_dewata/place/old.webp",
                    "position": 1,
                    "variant_status": "completed",
                    "variants_version": 1,
                    "source_etag": "old-etag",
                    "variants": {
                        "480": {
                            "url": "https://cdn.brodewata.com/bro_dewata/place/variants/v1/old-480.webp",
                            "width": 480,
                            "height": 360,
                        }
                    },
                }
            ]
        },
    }

    items = service.normalized_image_items(doc)
    item = items[0]

    assert len(items) == 1
    assert item["url"].endswith("/new.webp")
    assert item["r2_key"] == "bro_dewata/place/new.webp"
    assert "variant_status" not in item
    assert "variants" not in item
    assert service.destination_needs_image_variants(doc) is True


def test_gallery_payload_uses_variants_and_original_fallback(monkeypatch):
    monkeypatch.setattr(settings, "IMAGE_VARIANT_VERSION", 1)

    payloads = service.gallery_image_payloads(_variant_doc())

    assert payloads[0]["src"].endswith("1-768.webp")
    assert "1-480.webp 480w" in payloads[0]["srcset"]
    assert "1-1280.webp 1280w" in payloads[0]["srcset"]
    assert payloads[0]["has_variants"] is True
    assert payloads[1]["src"] == "https://cdn.brodewata.com/place/2.webp"
    assert payloads[1]["srcset"] == ""
    assert payloads[1]["has_variants"] is False


def test_feature_flag_and_canary_allowlist(monkeypatch):
    monkeypatch.setattr(settings, "IMAGE_VARIANT_ON_DEMAND_ENABLED", True)
    monkeypatch.setattr(
        settings,
        "IMAGE_VARIANT_ALLOWED_SLUGS",
        "pemulan-bali-farm-cooking-school-ubud, another-place",
    )

    assert service.image_variant_enabled_for_slug("pemulan-bali-farm-cooking-school-ubud") is True
    assert service.image_variant_enabled_for_slug("another-place") is True
    assert service.image_variant_enabled_for_slug("not-allowed") is False


def test_gallery_is_server_rendered_with_priority_and_lazy_hints(monkeypatch):
    monkeypatch.setattr(settings, "IMAGE_VARIANT_VERSION", 1)

    gallery = variant_patch._server_gallery_html(_variant_doc(), "Sample Destination")
    preload = variant_patch._hero_preload(_variant_doc())

    assert 'id="bd-gallery-main-image"' in gallery
    assert 'srcset="https://cdn.brodewata.com/place/variants/v1/1-480.webp 480w' in gallery
    assert 'loading="eager"' in gallery
    assert 'fetchpriority="high"' in gallery
    assert 'loading="lazy"' in gallery
    assert 'fetchpriority="low"' in gallery
    assert "data-bd-gallery-index" in gallery
    assert 'rel="preload" as="image"' in preload
    assert 'imagesrcset="' in preload
    assert detail_patch._gallery_images.__name__ == "_variant_gallery_images"
    assert detail_patch._inject_detail_html.__name__ == "_inject_detail_html_with_server_variants"


def test_variant_gallery_script_only_handles_thumbnail_interaction():
    script = variant_patch._VARIANT_GALLERY_SCRIPT_TEMPLATE

    assert "setMainImage" in script
    assert "data-bd-gallery-index" in script
    assert "replaceWith" not in script
    assert "wrapper.innerHTML" not in script


def test_variant_aware_destination_route_has_priority():
    detail_routes = [
        route
        for route in public_destinations.router.routes
        if getattr(route, "path", None) == "/{category_slug}/{property_slug}"
        and "GET" in (getattr(route, "methods", set()) or set())
    ]

    assert detail_routes
    assert detail_routes[0].endpoint.__name__ == "destination_detail_with_image_variants"
