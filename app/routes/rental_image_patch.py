from __future__ import annotations

import fastapi
from bson import ObjectId

from app.core.database import get_collection
from app.routes import rental_routes

_ORIGINAL_FASTAPI_INIT = fastapi.FastAPI.__init__
_ORIGINAL_RENTAL_UNIT = rental_routes._rental_unit


def _asset_url(value) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    if text.startswith(("http://", "https://", "/")):
        return text
    return f"/{text}"


def _rental_media_urls(product: dict) -> list[str]:
    media = product.get("media") or {}
    values: list[str] = []
    for item in media.get("rental_images") or []:
        value = item.get("url") if isinstance(item, dict) else item
        url = _asset_url(value)
        if url and url not in values:
            values.append(url)
    return values


def _explicit_product_rental_image(product: dict) -> str:
    transport = product.get("transport") or {}
    media_urls = _rental_media_urls(product)
    candidates = [
        product.get("cover_url"),
        transport.get("exterior_photo_url"),
        transport.get("interior_photo_url"),
        *(media_urls or []),
    ]
    for value in candidates:
        url = _asset_url(value)
        if url:
            return url
    return ""


def _best_product_rental_image(product: dict, tier: dict | None = None) -> str:
    return _explicit_product_rental_image(product) or _asset_url((tier or {}).get("cover_url")) or "/static/uploads/units/tier-standart-b04bf6.webp"


def _is_generic_rental_image(value: str | None) -> bool:
    text = str(value or "").strip().lower()
    if not text:
        return True
    return any(marker in text for marker in [
        "tier-standart",
        "tier-standard",
        "placeholder",
        "default",
        "generic",
    ])


def _patched_rental_unit(product: dict, tier_by_id: dict) -> dict:
    unit = _ORIGINAL_RENTAL_UNIT(product, tier_by_id)
    transport = product.get("transport") or {}
    tier = tier_by_id.get(transport.get("tier") or "") or {}
    media_urls = _rental_media_urls(product)
    best_image = _best_product_rental_image(product, tier)

    unit["cover_url"] = best_image
    unit["gallery_urls"] = media_urls or unit.get("gallery_urls") or []
    unit["gallery_1_url"] = (unit["gallery_urls"][0] if unit["gallery_urls"] else unit.get("gallery_1_url") or "")
    unit["gallery_2_url"] = (unit["gallery_urls"][1] if len(unit["gallery_urls"]) > 1 else unit.get("gallery_2_url") or "")

    exterior = _asset_url(transport.get("exterior_photo_url"))
    interior = _asset_url(transport.get("interior_photo_url"))
    unit["exterior_photo_url"] = exterior or best_image
    unit["interior_photo_url"] = interior or best_image
    return unit


async def _product_image_for_booking(booking: dict, *, explicit_only: bool = False) -> str:
    slug = str(booking.get("product_slug") or (booking.get("selected_vehicle") or {}).get("slug") or "").strip()
    if not slug:
        return ""
    product = await get_collection("products").find_one(
        {
            "slug": slug,
            "category_id": "transport",
            "service_types": "rental",
            "is_published": {"$ne": False},
        }
    )
    if not product:
        return ""
    if explicit_only:
        return _explicit_product_rental_image(product)
    transport = product.get("transport") or {}
    tier_id = transport.get("tier") or ""
    tier = await get_collection("master_tiers").find_one({"id": tier_id}) if tier_id else None
    return _best_product_rental_image(product, tier or {})


async def _repair_booking_rental_image(booking_id: ObjectId) -> None:
    booking = await get_collection("bookings").find_one({"_id": booking_id})
    if not booking:
        return
    if str(booking.get("service_type") or booking.get("module") or "") != "rental" and booking.get("source") != "public_rental":
        return

    vehicle = booking.get("selected_vehicle") or {}
    current_image = vehicle.get("cover_url") or vehicle.get("image") or booking.get("cover_url")
    explicit_product_image = await _product_image_for_booking(booking, explicit_only=True)
    product_image = explicit_product_image or await _product_image_for_booking(booking)
    if not product_image or product_image == current_image:
        return

    # If the product has an explicit admin cover/unit image, prefer it over any stale image already saved on the booking.
    # If it does not, only overwrite obvious generic placeholders.
    if not explicit_product_image and not _is_generic_rental_image(current_image):
        return

    await get_collection("bookings").update_one(
        {"_id": booking_id},
        {
            "$set": {
                "cover_url": product_image,
                "image": product_image,
                "selected_vehicle.cover_url": product_image,
                "selected_vehicle.image": product_image,
                "selected_vehicle.image_url": product_image,
            }
        },
    )


def _booking_id_from_payment_method_path(path: str) -> ObjectId | None:
    # /bookings/{booking_id}/payment-method
    parts = [part for part in path.strip("/").split("/") if part]
    if len(parts) >= 3 and parts[0] == "bookings" and parts[2] == "payment-method" and ObjectId.is_valid(parts[1]):
        return ObjectId(parts[1])
    return None


def _payment_code_from_payment_path(path: str) -> str:
    # /payments/{payment_code} or /payments/{payment_code}/process
    parts = [part for part in path.strip("/").split("/") if part]
    if len(parts) >= 2 and parts[0] == "payments" and parts[1] not in {"finish", "unfinish", "error"}:
        return parts[1]
    return ""


async def _repair_payment_booking_image(payment_code: str) -> None:
    payment = await get_collection("payments").find_one({"payment_code": payment_code})
    if not payment:
        return
    source = payment.get("source") or {}
    booking_id = source.get("id")
    if isinstance(booking_id, ObjectId):
        await _repair_booking_rental_image(booking_id)
    elif ObjectId.is_valid(str(booking_id)):
        await _repair_booking_rental_image(ObjectId(str(booking_id)))


def _install_rental_image_patch(app: fastapi.FastAPI) -> None:
    if getattr(app.state, "brod_rental_image_patch_registered", False):
        return

    @app.middleware("http")
    async def rental_payment_image_middleware(request: fastapi.Request, call_next):
        if request.method.upper() == "GET":
            path = request.url.path.rstrip("/")
            try:
                booking_id = _booking_id_from_payment_method_path(path)
                if booking_id:
                    await _repair_booking_rental_image(booking_id)
                else:
                    payment_code = _payment_code_from_payment_path(path)
                    if payment_code:
                        await _repair_payment_booking_image(payment_code)
            except Exception:
                pass
        return await call_next(request)

    app.state.brod_rental_image_patch_registered = True


def _custom_fastapi_init(self, *args, **kwargs):
    _ORIGINAL_FASTAPI_INIT(self, *args, **kwargs)
    _install_rental_image_patch(self)


rental_routes._rental_unit = _patched_rental_unit
fastapi.FastAPI.__init__ = _custom_fastapi_init
