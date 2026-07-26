from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from fastapi import Depends, HTTPException, Request
from fastapi.responses import RedirectResponse

from app.core.auth import require_admin
from app.core.database import get_collection
from app.routes import admin_products
from app.services.google_places_import_service import (
    GooglePlacesImportError,
    fetch_google_place_details,
)

router = admin_products.router


def _admin_identifier(admin: dict[str, Any] | None) -> str:
    admin = admin or {}
    return str(
        admin.get("_id")
        or admin.get("id")
        or admin.get("uid")
        or admin.get("email")
        or ""
    )


@router.post("/api/admin/google-places/details")
async def get_google_place_details_for_property(
    request: Request,
    admin: dict = Depends(require_admin),
):
    payload = await request.json()
    place_id = str(payload.get("place_id") or "").strip()
    if not place_id:
        raise HTTPException(status_code=400, detail="Google Place ID wajib diisi.")

    existing = await get_collection("properties").find_one(
        {"source.place_id": place_id},
        {"slug": 1, "nama_tempat": 1},
    )
    if existing:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "duplicate_place",
                "message": "Google Place ini sudah terdaftar.",
                "existing_property": {
                    "slug": existing.get("slug"),
                    "name": existing.get("nama_tempat"),
                    "edit_url": f"/admin/properties/{existing.get('slug')}/edit",
                },
            },
        )

    try:
        data = await fetch_google_place_details(place_id)
    except GooglePlacesImportError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    return {"success": True, "data": data}


@router.post("/api/admin/properties/{slug}/request-images")
async def request_property_images(
    slug: str,
    admin: dict = Depends(require_admin),
):
    collection = get_collection("properties")
    prop = await collection.find_one({"slug": slug})
    if not prop:
        raise HTTPException(status_code=404, detail="Property tidak ditemukan.")

    if prop.get("mandatory_lock") is True:
        raise HTTPException(status_code=409, detail="Property sedang dikunci oleh Mandatory Lock.")

    images = prop.get("images") or []
    if images or prop.get("cover_url"):
        raise HTTPException(
            status_code=409,
            detail="Property sudah memiliki gambar. Hapus gambar lama terlebih dahulu jika ingin meminta ulang.",
        )

    enrichment = prop.get("enrichment") or {}
    status = str(enrichment.get("image_status") or "").strip()
    if status in {"pending", "processing"} and enrichment.get("image_requested") is True:
        raise HTTPException(status_code=409, detail="Permintaan gambar sedang diproses.")

    name = str(prop.get("nama_tempat") or prop.get("name") or "").strip()
    address = str((prop.get("alamat") or {}).get("alamat_lengkap") or "").strip()
    if not name or not address:
        raise HTTPException(
            status_code=400,
            detail="Nama tempat dan alamat lengkap wajib tersedia sebelum meminta gambar.",
        )

    now = datetime.now(timezone.utc)
    await collection.update_one(
        {"_id": prop["_id"]},
        {
            "$set": {
                "enrichment.image_requested": True,
                "enrichment.image_status": "pending",
                "enrichment.image_requested_at": now,
                "enrichment.image_requested_by": _admin_identifier(admin),
                "enrichment.image_retry_count": 0,
                "updated_at": now,
            },
            "$unset": {
                "enrichment.image_error": "",
                "enrichment.image_failed_at": "",
                "enrichment.image_worker_id": "",
            },
        },
    )

    return {
        "success": True,
        "slug": slug,
        "status": "pending",
        "message": f"Permintaan gambar untuk {name} masuk antrean.",
    }


@router.get("/api/admin/properties/{slug}/image-status")
async def get_property_image_status(
    slug: str,
    admin: dict = Depends(require_admin),
):
    prop = await get_collection("properties").find_one(
        {"slug": slug},
        {
            "images": 1,
            "cover_url": 1,
            "mandatory_lock": 1,
            "enrichment.image_status": 1,
            "enrichment.image_requested": 1,
            "enrichment.image_count": 1,
            "enrichment.image_error": 1,
            "enrichment.image_requested_at": 1,
            "enrichment.image_started_at": 1,
            "enrichment.image_generated_at": 1,
        },
    )
    if not prop:
        raise HTTPException(status_code=404, detail="Property tidak ditemukan.")

    enrichment = prop.get("enrichment") or {}
    images = prop.get("images") or []
    return {
        "status": enrichment.get("image_status") or ("completed" if images else "idle"),
        "requested": enrichment.get("image_requested") is True,
        "image_count": enrichment.get("image_count") or len(images),
        "has_images": bool(images or prop.get("cover_url")),
        "mandatory_lock": prop.get("mandatory_lock") is True,
        "error": enrichment.get("image_error"),
        "requested_at": enrichment.get("image_requested_at"),
        "started_at": enrichment.get("image_started_at"),
        "generated_at": enrichment.get("image_generated_at"),
    }


def _parse_google_types(raw_value: Any) -> list[str]:
    try:
        parsed = json.loads(str(raw_value or "[]"))
    except json.JSONDecodeError:
        return []
    if not isinstance(parsed, list):
        return []
    values: list[str] = []
    for value in parsed:
        cleaned = str(value or "").strip()
        if cleaned and cleaned not in values:
            values.append(cleaned)
    return values


def _install_create_property_wrapper() -> None:
    for route in admin_products.router.routes:
        methods = set(getattr(route, "methods", set()) or set())
        if getattr(route, "path", None) != "/admin/properties/create" or "POST" not in methods:
            continue
        if getattr(route, "_google_places_wrapper_installed", False):
            return

        original_call = route.dependant.call

        async def wrapped_create_property(request: Request, admin: dict = Depends(require_admin)):
            form = await request.form()
            place_id = admin_products._clean_text(form.get("place_id"))

            if place_id:
                existing = await get_collection("properties").find_one({"source.place_id": place_id})
                if existing:
                    form_values = {
                        key: admin_products._clean_text(form.get(key))
                        for key in form.keys()
                        if key != "image_files"
                    }
                    return admin_products.templates.TemplateResponse(
                        "admin/products/property_create.html",
                        {
                            "request": request,
                            "title": "Create Property - Bro Dewata Admin",
                            "admin": admin,
                            **admin_products._property_create_form_context(
                                form_values,
                                "Google Place ini sudah terdaftar.",
                            ),
                        },
                        status_code=409,
                    )

            response = await original_call(request=request, admin=admin)
            imported_from_google = admin_products._clean_text(
                form.get("google_place_imported")
            ) == "1"
            if not (
                isinstance(response, RedirectResponse)
                and response.status_code == 303
                and place_id
                and imported_from_google
            ):
                return response

            nama_tempat = admin_products._clean_text(form.get("nama_tempat"))
            slug = admin_products._slugify(
                admin_products._clean_text(form.get("slug")) or nama_tempat
            )
            google_types = _parse_google_types(form.get("google_types_json"))
            google_primary_type = admin_products._clean_text(form.get("google_primary_type"))
            if google_primary_type and google_primary_type not in google_types:
                google_types.insert(0, google_primary_type)

            now = datetime.now(timezone.utc)
            source_updates: dict[str, Any] = {
                "source.provider": "google_places_api",
                "source.category_mapping_status": (
                    admin_products._clean_text(form.get("category_mapping_status"))
                    or "mapped"
                ),
                "source.google_type_label": admin_products._clean_text(
                    form.get("google_type_label")
                ),
                "source.imported_at": now,
                "updated_at": now,
            }
            if google_primary_type:
                source_updates["source.primary_type"] = google_primary_type
            if google_types:
                source_updates["source.types"] = google_types

            await get_collection("properties").update_one(
                {"slug": slug, "source.place_id": place_id},
                {"$set": source_updates},
            )
            return response

        route.endpoint = wrapped_create_property
        route.dependant.call = wrapped_create_property
        setattr(route, "_google_places_wrapper_installed", True)
        return


_install_create_property_wrapper()
