from __future__ import annotations

from typing import Any
from urllib.parse import quote

from fastapi import Depends, Form, HTTPException
from fastapi.responses import RedirectResponse

from app.core.auth import require_admin
from app.core.database import get_collection
from app.routes import admin_rental
from app.services.r2_storage_service import R2StorageError, delete_r2_objects, r2_key_from_public_url

router = admin_rental.router


def _add_r2_key(keys: list[str], value: Any) -> None:
    if not value:
        return

    if isinstance(value, dict):
        key = str(value.get("r2_key") or "").strip()
        url = str(value.get("url") or "").strip()
    else:
        key = ""
        url = str(value or "").strip()

    if not key and url:
        key = r2_key_from_public_url(url) or ""

    if key and key not in keys:
        keys.append(key)


def _r2_keys_from_unit(unit: dict[str, Any]) -> list[str]:
    keys: list[str] = []
    transport = unit.get("transport") or {}
    media = unit.get("media") or {}

    for image in media.get("rental_images") or []:
        _add_r2_key(keys, image)

    _add_r2_key(keys, unit.get("cover_url"))
    _add_r2_key(keys, transport.get("exterior_photo_url"))
    _add_r2_key(keys, transport.get("interior_photo_url"))

    for image in unit.get("images") or []:
        _add_r2_key(keys, image)

    return keys


def _image_url(value: Any) -> str:
    if isinstance(value, dict):
        value = value.get("url")
    return str(value or "").strip()


def _same_url(left: Any, right: Any) -> bool:
    return _image_url(left) == _image_url(right)


def _first_remaining_image(unit: dict[str, Any], removed_url: str) -> str | None:
    for image in unit.get("images") or []:
        url = _image_url(image)
        if url and url != removed_url:
            return url
    media = unit.get("media") or {}
    for image in media.get("rental_images") or []:
        url = _image_url(image)
        if url and url != removed_url:
            return url
    return None


@router.post("/admin/rental/units/{slug}/images/set-cover", include_in_schema=False)
async def rental_unit_image_set_cover(slug: str, image_url: str = Form(...), admin: dict = Depends(require_admin)):
    collection = get_collection("products")
    unit = await collection.find_one({"slug": slug})
    if not unit:
        raise HTTPException(status_code=404, detail="Rental unit not found")

    image_url = _image_url(image_url)
    if not image_url:
        return RedirectResponse(url=f"/admin/rental/units/{slug}/edit?image_error=missing", status_code=303)

    images = [url for url in [_image_url(item) for item in unit.get("images") or []] if url and url != image_url]
    images.insert(0, image_url)
    await collection.update_one(
        {"_id": unit["_id"]},
        {"$set": {"cover_url": image_url, "images": images}},
    )
    return RedirectResponse(url=f"/admin/rental/units/{slug}/edit?cover_updated=1", status_code=303)


@router.post("/admin/rental/units/{slug}/images/remove", include_in_schema=False)
async def rental_unit_image_remove(slug: str, image_url: str = Form(...), admin: dict = Depends(require_admin)):
    collection = get_collection("products")
    unit = await collection.find_one({"slug": slug})
    if not unit:
        raise HTTPException(status_code=404, detail="Rental unit not found")

    image_url = _image_url(image_url)
    if not image_url:
        return RedirectResponse(url=f"/admin/rental/units/{slug}/edit?image_error=missing", status_code=303)

    media = unit.get("media") or {}
    transport = unit.get("transport") or {}
    rental_images = [image for image in media.get("rental_images") or [] if not _same_url(image, image_url)]
    images = [url for url in [_image_url(item) for item in unit.get("images") or []] if url and url != image_url]
    fallback_cover = _first_remaining_image({"images": images, "media": {"rental_images": rental_images}}, image_url)

    set_values: dict[str, Any] = {
        "media.rental_images": rental_images,
        "images": images,
    }
    unset_values: dict[str, str] = {}

    if _same_url(unit.get("cover_url"), image_url):
        if fallback_cover:
            set_values["cover_url"] = fallback_cover
        else:
            unset_values["cover_url"] = ""
    if _same_url(transport.get("exterior_photo_url"), image_url):
        unset_values["transport.exterior_photo_url"] = ""
    if _same_url(transport.get("interior_photo_url"), image_url):
        unset_values["transport.interior_photo_url"] = ""

    update_doc: dict[str, Any] = {"$set": set_values}
    if unset_values:
        update_doc["$unset"] = unset_values

    keys: list[str] = []
    _add_r2_key(keys, image_url)
    try:
        delete_r2_objects(keys)
    except R2StorageError as exc:
        error = quote(str(exc))
        return RedirectResponse(url=f"/admin/rental/units/{slug}/edit?delete_error={error}", status_code=303)

    await collection.update_one({"_id": unit["_id"]}, update_doc)
    return RedirectResponse(url=f"/admin/rental/units/{slug}/edit?image_removed=1", status_code=303)


@router.post("/admin/rental/units/{slug}/delete", include_in_schema=False)
async def rental_unit_delete(slug: str, admin: dict = Depends(require_admin)):
    collection = get_collection("products")
    unit = await collection.find_one({"slug": slug})
    if not unit:
        raise HTTPException(status_code=404, detail="Rental unit not found")

    keys = _r2_keys_from_unit(unit)
    try:
        result = delete_r2_objects(keys)
    except R2StorageError as exc:
        error = quote(str(exc))
        return RedirectResponse(url=f"/admin/rental/units/{slug}/edit?delete_error={error}", status_code=303)

    await collection.delete_one({"_id": unit["_id"]})
    return RedirectResponse(url=f"/admin/rental/units?deleted=1&deleted_images={result.deleted}", status_code=303)
