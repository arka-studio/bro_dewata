from __future__ import annotations

from typing import Any
from urllib.parse import quote

from fastapi import Depends, HTTPException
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
