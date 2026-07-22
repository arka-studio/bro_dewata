from __future__ import annotations

import logging
import re
import unicodedata
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from bson import ObjectId
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app.core.auth import require_admin
from app.core.database import get_collection

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/admin/destination-areas", tags=["Admin Destination Areas"])
templates = Jinja2Templates(directory="app/templates")

COLLECTION_NAME = "destination_areas"
UPLOAD_DIRECTORY = Path("static/uploads/destination-areas")
MAX_IMAGE_BYTES = 8 * 1024 * 1024
ALLOWED_IMAGE_TYPES = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/avif": ".avif",
}

_indexes_ready = False


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _slugify(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", str(value or ""))
    ascii_value = normalized.encode("ascii", "ignore").decode("ascii").lower()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_value).strip("-")
    return slug[:100]


def _split_aliases(value: str | None) -> list[str]:
    aliases: list[str] = []
    seen: set[str] = set()
    for item in re.split(r"[\n,;]+", str(value or "")):
        alias = " ".join(item.strip().split())
        key = alias.casefold()
        if not alias or key in seen:
            continue
        seen.add(key)
        aliases.append(alias)
    return aliases


def _safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _identifier_query(identifier: str) -> dict[str, Any]:
    identifier = str(identifier or "").strip()
    clauses: list[dict[str, Any]] = [{"slug": identifier}]
    if ObjectId.is_valid(identifier):
        clauses.insert(0, {"_id": ObjectId(identifier)})
    return clauses[0] if len(clauses) == 1 else {"$or": clauses}


def _serialize_area(doc: dict[str, Any]) -> dict[str, Any]:
    item = dict(doc)
    item["id"] = str(item.pop("_id", ""))
    item["name"] = str(item.get("name") or "Untitled Area")
    item["slug"] = str(item.get("slug") or "")
    item["aliases"] = list(item.get("aliases") or [])
    item["display_order"] = _safe_int(item.get("display_order"), 0)
    item["is_published"] = item.get("is_published") is True
    item["is_archived"] = item.get("is_archived") is True
    item["image_url"] = str(item.get("image_url") or "")
    return item


async def _ensure_indexes() -> None:
    global _indexes_ready
    if _indexes_ready:
        return
    try:
        collection = get_collection(COLLECTION_NAME)
        await collection.create_index("slug", unique=True, name="destination_area_slug_unique")
        await collection.create_index(
            [("is_archived", 1), ("is_published", 1), ("display_order", 1)],
            name="destination_area_public_order",
        )
        _indexes_ready = True
    except Exception:
        logger.exception("Unable to initialize destination area indexes")


def _local_image_path(image_url: str | None) -> Path | None:
    value = str(image_url or "").strip()
    prefix = "/static/uploads/destination-areas/"
    if not value.startswith(prefix):
        return None
    filename = Path(value).name
    if not filename:
        return None
    return UPLOAD_DIRECTORY / filename


def _delete_local_image(image_url: str | None) -> None:
    path = _local_image_path(image_url)
    if not path:
        return
    try:
        if path.exists() and path.is_file():
            path.unlink()
    except OSError:
        logger.warning("Unable to remove destination area image: %s", path, exc_info=True)


async def _save_uploaded_image(upload: UploadFile | None, slug: str) -> str:
    if upload is None or not upload.filename:
        return ""

    content_type = str(upload.content_type or "").lower()
    suffix = ALLOWED_IMAGE_TYPES.get(content_type)
    if not suffix:
        raise HTTPException(status_code=400, detail="Image must be JPG, PNG, WebP, or AVIF.")

    content = await upload.read(MAX_IMAGE_BYTES + 1)
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded image is empty.")
    if len(content) > MAX_IMAGE_BYTES:
        raise HTTPException(status_code=400, detail="Image size must not exceed 8 MB.")

    UPLOAD_DIRECTORY.mkdir(parents=True, exist_ok=True)
    safe_slug = _slugify(slug) or "destination-area"
    filename = f"{safe_slug}-{uuid.uuid4().hex[:10]}{suffix}"
    target = UPLOAD_DIRECTORY / filename
    target.write_bytes(content)
    return f"/static/uploads/destination-areas/{filename}"


async def _find_area(identifier: str) -> dict[str, Any]:
    area = await get_collection(COLLECTION_NAME).find_one(_identifier_query(identifier))
    if not area:
        raise HTTPException(status_code=404, detail="Destination area not found.")
    return area


async def _slug_exists(slug: str, exclude_id: ObjectId | None = None) -> bool:
    query: dict[str, Any] = {"slug": slug}
    if exclude_id is not None:
        query["_id"] = {"$ne": exclude_id}
    return await get_collection(COLLECTION_NAME).find_one(query, {"_id": 1}) is not None


async def _property_counts_by_area() -> dict[str, int]:
    counts: dict[str, int] = {}
    try:
        cursor = get_collection("properties").aggregate(
            [
                {"$match": {"area_slug": {"$type": "string", "$ne": ""}}},
                {"$group": {"_id": "$area_slug", "count": {"$sum": 1}}},
            ]
        )
        for row in await cursor.to_list(length=5000):
            slug = str(row.get("_id") or "").strip()
            if slug:
                counts[slug] = _safe_int(row.get("count"), 0)
    except Exception:
        logger.exception("Unable to count properties assigned to destination areas")
    return counts


async def _alias_suggestions(existing_aliases: list[str] | None = None) -> list[dict[str, Any]]:
    existing = {str(alias).casefold() for alias in (existing_aliases or [])}
    suggestions: list[dict[str, Any]] = []
    try:
        cursor = get_collection("properties").aggregate(
            [
                {
                    "$match": {
                        "is_published": {"$ne": False},
                        "hidden": {"$ne": True},
                    }
                },
                {
                    "$project": {
                        "values": [
                            "$alamat.kecamatan",
                            "$alamat.kelurahan",
                            "$alamat.desa",
                            "$alamat.kabupaten",
                        ],
                        "example": {
                            "$ifNull": [
                                "$alamat.alamat_lengkap",
                                {"$ifNull": ["$formatted_address", "$address"]},
                            ]
                        },
                    }
                },
                {"$unwind": "$values"},
                {"$match": {"values": {"$type": "string", "$nin": ["", "Bali", "Indonesia"]}}},
                {
                    "$group": {
                        "_id": "$values",
                        "count": {"$sum": 1},
                        "example": {"$first": "$example"},
                    }
                },
                {"$sort": {"count": -1, "_id": 1}},
                {"$limit": 100},
            ]
        )
        rows = await cursor.to_list(length=100)
        seen: set[str] = set()
        for row in rows:
            value = " ".join(str(row.get("_id") or "").strip().split())
            key = value.casefold()
            if len(value) < 2 or key in seen:
                continue
            seen.add(key)
            suggestions.append(
                {
                    "value": value,
                    "count": _safe_int(row.get("count"), 0),
                    "example": str(row.get("example") or ""),
                    "selected": key in existing,
                }
            )
    except Exception:
        logger.exception("Unable to build destination area alias suggestions")
    return suggestions


def _form_values(
    *,
    name: str,
    slug: str,
    short_description: str,
    aliases: str,
    seo_title: str,
    seo_description: str,
    display_order: int,
    is_published: str | None,
) -> dict[str, Any]:
    clean_name = " ".join(str(name or "").strip().split())
    clean_slug = _slugify(slug or clean_name)
    if not clean_name:
        raise HTTPException(status_code=400, detail="Area name is required.")
    if not clean_slug:
        raise HTTPException(status_code=400, detail="A valid slug is required.")

    return {
        "name": clean_name,
        "slug": clean_slug,
        "short_description": str(short_description or "").strip(),
        "aliases": _split_aliases(aliases),
        "seo_title": str(seo_title or "").strip(),
        "seo_description": str(seo_description or "").strip(),
        "display_order": max(_safe_int(display_order), 0),
        "is_published": is_published is not None,
    }


@router.get("", response_class=HTMLResponse)
@router.get("/", response_class=HTMLResponse, include_in_schema=False)
async def destination_areas_list(
    request: Request,
    q: str = Query(""),
    status: str = Query("active"),
    admin: dict = Depends(require_admin),
):
    await _ensure_indexes()
    query: dict[str, Any] = {}
    search = str(q or "").strip()
    if search:
        regex = {"$regex": re.escape(search), "$options": "i"}
        query["$or"] = [{"name": regex}, {"slug": regex}, {"aliases": regex}]

    if status == "published":
        query.update({"is_published": True, "is_archived": {"$ne": True}})
    elif status == "draft":
        query.update({"is_published": {"$ne": True}, "is_archived": {"$ne": True}})
    elif status == "archived":
        query["is_archived"] = True
    elif status == "all":
        pass
    else:
        status = "active"
        query["is_archived"] = {"$ne": True}

    collection = get_collection(COLLECTION_NAME)
    docs = await collection.find(query).sort([("display_order", 1), ("name", 1)]).to_list(length=1000)
    property_counts = await _property_counts_by_area()
    areas = []
    for doc in docs:
        item = _serialize_area(doc)
        item["property_count"] = property_counts.get(item["slug"], 0)
        areas.append(item)

    stats = {
        "total": await collection.count_documents({}),
        "published": await collection.count_documents({"is_published": True, "is_archived": {"$ne": True}}),
        "draft": await collection.count_documents({"is_published": {"$ne": True}, "is_archived": {"$ne": True}}),
        "archived": await collection.count_documents({"is_archived": True}),
    }

    return templates.TemplateResponse(
        "admin/destination_areas/list.html",
        {
            "request": request,
            "admin": admin,
            "title": "Destination Areas — Bro Dewata Admin",
            "areas": areas,
            "stats": stats,
            "current_q": search,
            "current_status": status,
        },
    )


@router.get("/new", response_class=HTMLResponse)
async def destination_area_create_form(request: Request, admin: dict = Depends(require_admin)):
    await _ensure_indexes()
    return templates.TemplateResponse(
        "admin/destination_areas/form.html",
        {
            "request": request,
            "admin": admin,
            "title": "Create Destination Area — Bro Dewata Admin",
            "page_heading": "Create Destination Area",
            "form_action": "/admin/destination-areas/new",
            "area": {
                "name": "",
                "slug": "",
                "short_description": "",
                "aliases": [],
                "seo_title": "",
                "seo_description": "",
                "display_order": 0,
                "is_published": False,
                "is_archived": False,
                "image_url": "",
            },
            "alias_suggestions": await _alias_suggestions(),
            "is_edit": False,
        },
    )


@router.post("/new")
async def destination_area_create(
    name: str = Form(...),
    slug: str = Form(""),
    short_description: str = Form(""),
    aliases: str = Form(""),
    seo_title: str = Form(""),
    seo_description: str = Form(""),
    display_order: int = Form(0),
    is_published: str | None = Form(None),
    image: UploadFile | None = File(None),
    admin: dict = Depends(require_admin),
):
    del admin
    await _ensure_indexes()
    values = _form_values(
        name=name,
        slug=slug,
        short_description=short_description,
        aliases=aliases,
        seo_title=seo_title,
        seo_description=seo_description,
        display_order=display_order,
        is_published=is_published,
    )
    if await _slug_exists(values["slug"]):
        raise HTTPException(status_code=409, detail="This destination area slug is already in use.")

    image_url = await _save_uploaded_image(image, values["slug"])
    now = _utcnow()
    document = {
        **values,
        "image_url": image_url,
        "is_archived": False,
        "created_at": now,
        "updated_at": now,
    }
    result = await get_collection(COLLECTION_NAME).insert_one(document)
    return RedirectResponse(
        url=f"/admin/destination-areas/{result.inserted_id}/edit?created=1",
        status_code=303,
    )


@router.get("/{identifier}/edit", response_class=HTMLResponse)
async def destination_area_edit_form(identifier: str, request: Request, admin: dict = Depends(require_admin)):
    await _ensure_indexes()
    area = _serialize_area(await _find_area(identifier))
    return templates.TemplateResponse(
        "admin/destination_areas/form.html",
        {
            "request": request,
            "admin": admin,
            "title": f"Edit {area['name']} — Bro Dewata Admin",
            "page_heading": f"Edit {area['name']}",
            "form_action": f"/admin/destination-areas/{area['id']}/edit",
            "area": area,
            "alias_suggestions": await _alias_suggestions(area["aliases"]),
            "is_edit": True,
        },
    )


@router.post("/{identifier}/edit")
async def destination_area_update(
    identifier: str,
    name: str = Form(...),
    slug: str = Form(""),
    short_description: str = Form(""),
    aliases: str = Form(""),
    seo_title: str = Form(""),
    seo_description: str = Form(""),
    display_order: int = Form(0),
    is_published: str | None = Form(None),
    remove_image: str | None = Form(None),
    image: UploadFile | None = File(None),
    admin: dict = Depends(require_admin),
):
    del admin
    await _ensure_indexes()
    existing = await _find_area(identifier)
    values = _form_values(
        name=name,
        slug=slug,
        short_description=short_description,
        aliases=aliases,
        seo_title=seo_title,
        seo_description=seo_description,
        display_order=display_order,
        is_published=is_published,
    )
    if await _slug_exists(values["slug"], exclude_id=existing["_id"]):
        raise HTTPException(status_code=409, detail="This destination area slug is already in use.")

    previous_image = str(existing.get("image_url") or "")
    image_url = previous_image
    uploaded_image = await _save_uploaded_image(image, values["slug"])
    if uploaded_image:
        image_url = uploaded_image
    elif remove_image is not None:
        image_url = ""

    update = {
        **values,
        "image_url": image_url,
        "updated_at": _utcnow(),
    }
    await get_collection(COLLECTION_NAME).update_one({"_id": existing["_id"]}, {"$set": update})

    if previous_image and previous_image != image_url:
        _delete_local_image(previous_image)

    return RedirectResponse(
        url=f"/admin/destination-areas/{existing['_id']}/edit?updated=1",
        status_code=303,
    )


@router.post("/{identifier}/archive")
async def destination_area_archive(identifier: str, admin: dict = Depends(require_admin)):
    del admin
    area = await _find_area(identifier)
    await get_collection(COLLECTION_NAME).update_one(
        {"_id": area["_id"]},
        {
            "$set": {
                "is_archived": True,
                "is_published": False,
                "archived_at": _utcnow(),
                "updated_at": _utcnow(),
            }
        },
    )
    return RedirectResponse(url="/admin/destination-areas?status=archived&archived=1", status_code=303)


@router.post("/{identifier}/restore")
async def destination_area_restore(identifier: str, admin: dict = Depends(require_admin)):
    del admin
    area = await _find_area(identifier)
    await get_collection(COLLECTION_NAME).update_one(
        {"_id": area["_id"]},
        {
            "$set": {
                "is_archived": False,
                "updated_at": _utcnow(),
            },
            "$unset": {"archived_at": ""},
        },
    )
    return RedirectResponse(url="/admin/destination-areas?restored=1", status_code=303)


@router.post("/{identifier}/delete")
async def destination_area_delete(
    identifier: str,
    confirm_slug: str = Form(...),
    admin: dict = Depends(require_admin),
):
    del admin
    area = await _find_area(identifier)
    if area.get("is_archived") is not True:
        raise HTTPException(status_code=409, detail="Archive this area before deleting it permanently.")
    if str(confirm_slug or "").strip() != str(area.get("slug") or ""):
        raise HTTPException(status_code=400, detail="Delete confirmation does not match the area slug.")

    assigned_count = await get_collection("properties").count_documents({"area_slug": area.get("slug")})
    if assigned_count:
        raise HTTPException(
            status_code=409,
            detail=f"This area is still assigned to {assigned_count} properties and cannot be deleted.",
        )

    await get_collection(COLLECTION_NAME).delete_one({"_id": area["_id"]})
    _delete_local_image(area.get("image_url"))
    return RedirectResponse(url="/admin/destination-areas?deleted=1", status_code=303)
