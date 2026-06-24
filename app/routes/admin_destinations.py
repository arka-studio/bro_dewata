from __future__ import annotations

import math
import re
from datetime import datetime, timezone
from typing import Any

from bson import ObjectId
from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app.core.auth import require_admin
from app.core.database import get_collection

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")


def _serialize(value: Any) -> Any:
    if isinstance(value, ObjectId):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, list):
        return [_serialize(item) for item in value]
    if isinstance(value, dict):
        return {key: _serialize(item) for key, item in value.items()}
    return value


def _float_value(value: Any, default: float = 0.0) -> float:
    try:
        if value in (None, ""):
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def _int_value(value: Any, default: int = 0) -> int:
    try:
        if value in (None, ""):
            return default
        return int(float(value))
    except (TypeError, ValueError):
        return default


def _first_value(*values: Any) -> Any:
    for value in values:
        if value not in (None, ""):
            return value
    return None


def _destination_rating(doc: dict) -> float:
    source = doc.get("source") or {}
    return _float_value(_first_value(doc.get("rating"), source.get("rating")), 0.0)


def _destination_reviews(doc: dict) -> int:
    source = doc.get("source") or {}
    return _int_value(
        _first_value(
            doc.get("user_ratings_total"),
            doc.get("user_rating_count"),
            doc.get("reviews_count"),
            source.get("user_ratings_total"),
            source.get("user_rating_count"),
            source.get("reviews_count"),
        ),
        0,
    )


def _cover_image(doc: dict) -> str | None:
    cover = doc.get("cover_url") or doc.get("image_url")
    if cover:
        return cover
    images = doc.get("images") or []
    if isinstance(images, list) and images:
        first = images[0]
        if isinstance(first, dict):
            return first.get("url") or first.get("src")
        return str(first) if first else None
    return None


def _image_count(doc: dict) -> int:
    images = doc.get("images") or []
    return len(images) if isinstance(images, list) else 0


def _location_label(doc: dict) -> str:
    address = doc.get("alamat") or {}
    parts = [
        address.get("kecamatan"),
        address.get("kabupaten"),
        address.get("provinsi"),
    ]
    label = ", ".join(str(part) for part in parts if part)
    return label or address.get("alamat_lengkap") or doc.get("formatted_address") or doc.get("address") or "-"


def _prepare_destination(doc: dict) -> dict:
    item = _serialize(doc)
    item["name"] = item.get("nama_tempat") or item.get("name") or item.get("title") or "Untitled Destination"
    item["slug"] = item.get("slug") or str(item.get("_id"))
    item["category"] = item.get("tipe_produk") or item.get("category") or item.get("type") or "destination"
    item["rating"] = _destination_rating(doc)
    item["reviews"] = _destination_reviews(doc)
    item["cover_src"] = _cover_image(doc)
    item["image_count"] = _image_count(doc)
    item["has_image"] = bool(item["cover_src"] or item["image_count"])
    item["is_published"] = doc.get("is_published") is not False
    item["is_popular"] = doc.get("is_popular") is True
    item["location"] = _location_label(doc)
    item["quality_ok"] = item["rating"] >= 4.0 and item["reviews"] >= 50 and item["has_image"]
    return item


def _has_image_query() -> dict:
    return {
        "$or": [
            {"cover_url": {"$nin": [None, ""]}},
            {"image_url": {"$nin": [None, ""]}},
            {"images.0": {"$exists": True}},
        ]
    }


def _quality_query() -> dict:
    return {
        "$and": [
            {"$or": [{"rating": {"$gte": 4}}, {"source.rating": {"$gte": 4}}]},
            {"$or": [
                {"user_ratings_total": {"$gte": 50}},
                {"user_rating_count": {"$gte": 50}},
                {"reviews_count": {"$gte": 50}},
                {"source.user_ratings_total": {"$gte": 50}},
                {"source.user_rating_count": {"$gte": 50}},
                {"source.reviews_count": {"$gte": 50}},
            ]},
            _has_image_query(),
        ]
    }


def _build_query(q: str, status: str, category: str, image: str, quality: str) -> dict:
    query: dict[str, Any] = {}
    ands: list[dict[str, Any]] = []

    if q.strip():
        rx = {"$regex": re.escape(q.strip()), "$options": "i"}
        ands.append({"$or": [
            {"nama_tempat": rx},
            {"name": rx},
            {"slug": rx},
            {"tipe_produk": rx},
            {"formatted_address": rx},
            {"alamat.alamat_lengkap": rx},
            {"alamat.kecamatan": rx},
            {"alamat.kabupaten": rx},
        ]})

    if status == "published":
        query["is_published"] = {"$ne": False}
    elif status == "hidden":
        query["is_published"] = False

    if category != "all":
        query["tipe_produk"] = category

    if image == "with_image":
        ands.append(_has_image_query())
    elif image == "without_image":
        ands.append({"$and": [
            {"$or": [{"cover_url": {"$in": [None, ""]}}, {"cover_url": {"$exists": False}}]},
            {"$or": [{"image_url": {"$in": [None, ""]}}, {"image_url": {"$exists": False}}]},
            {"images.0": {"$exists": False}},
        ]})

    if quality == "high_quality":
        ands.append(_quality_query())
    elif quality == "needs_review":
        ands.append({"$nor": [_quality_query()]})

    if ands:
        query["$and"] = ands
    return query


def _page_items(current_page: int, total_pages: int) -> list[int | str]:
    if total_pages <= 7:
        return list(range(1, total_pages + 1))
    if current_page <= 4:
        return [1, 2, 3, 4, "...", total_pages]
    if current_page >= total_pages - 3:
        return [1, "...", total_pages - 3, total_pages - 2, total_pages - 1, total_pages]
    return [1, "...", current_page - 2, current_page - 1, current_page, current_page + 1, current_page + 2, "...", total_pages]


async def _category_options() -> list[str]:
    values = await get_collection("properties").distinct("tipe_produk")
    return sorted(str(value) for value in values if value)


@router.get("/admin/properties", response_class=HTMLResponse)
async def destinations_list(
    request: Request,
    q: str = Query(""),
    status: str = Query("all"),
    category: str = Query("all"),
    image: str = Query("all"),
    quality: str = Query("all"),
    page: int = Query(1, ge=1),
    limit: int = Query(50, ge=1, le=200),
    admin: dict = Depends(require_admin),
):
    collection = get_collection("properties")
    query = _build_query(q, status, category, image, quality)
    total_items = await collection.count_documents(query)
    total_pages = max(1, math.ceil(total_items / limit))
    current_page = min(page, total_pages)
    skip = (current_page - 1) * limit

    docs = await collection.find(query).sort("updated_at", -1).skip(skip).limit(limit).to_list(length=limit)
    destinations = [_prepare_destination(doc) for doc in docs]

    stats = {
        "total": await collection.count_documents({}),
        "published": await collection.count_documents({"is_published": {"$ne": False}}),
        "with_images": await collection.count_documents(_has_image_query()),
        "quality": await collection.count_documents(_quality_query()),
    }
    pagination = {
        "page": current_page,
        "limit": limit,
        "total_items": total_items,
        "total_pages": total_pages,
        "has_prev": current_page > 1,
        "has_next": current_page < total_pages,
        "prev_page": current_page - 1,
        "next_page": current_page + 1,
        "start_item": skip + 1 if total_items else 0,
        "end_item": min(skip + limit, total_items),
        "page_items": _page_items(current_page, total_pages),
    }

    return templates.TemplateResponse(
        "admin/destinations/list.html",
        {
            "request": request,
            "admin": admin,
            "title": "Destinations — Bro Dewata Admin",
            "destinations": destinations,
            "stats": stats,
            "categories": await _category_options(),
            "current_q": q,
            "current_status": status,
            "current_category": category,
            "current_image": image,
            "current_quality": quality,
            "pagination": pagination,
        },
    )


@router.post("/admin/properties/{slug}/status", response_class=HTMLResponse)
async def destination_status_update(
    slug: str,
    status: str = Form(...),
    admin: dict = Depends(require_admin),
):
    is_published = status == "published"
    if status not in {"published", "hidden"}:
        raise HTTPException(status_code=400, detail="Invalid status")

    update_doc: dict[str, Any] = {
        "is_published": is_published,
        "updated_at": datetime.now(timezone.utc),
    }
    if is_published:
        update_doc["hidden_at"] = None
        update_doc["hidden_reason"] = None
    else:
        update_doc["hidden_at"] = datetime.now(timezone.utc)
        update_doc["hidden_reason"] = "admin_hidden"

    result = await get_collection("properties").update_one({"slug": slug}, {"$set": update_doc})
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Destination not found")
    return RedirectResponse(url=f"/admin/properties?status_updated=1", status_code=303)
