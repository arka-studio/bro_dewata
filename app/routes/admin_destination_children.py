from __future__ import annotations

import json
from datetime import datetime
from decimal import Decimal
from typing import Any

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app.core.auth import require_admin
from app.core.database import get_collection

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")


def _json_safe(value: Any) -> Any:
    if isinstance(value, ObjectId):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, list):
        return [_json_safe(item) for item in value]
    if isinstance(value, dict):
        return {key: _json_safe(item) for key, item in value.items()}
    return value


async def _get_destination(slug: str) -> dict:
    doc = await get_collection("properties").find_one({"slug": slug})
    if not doc:
        raise HTTPException(status_code=404, detail="Destination not found")
    item = _json_safe(doc)
    item["name"] = item.get("nama_tempat") or item.get("name") or item.get("title") or slug
    item["is_listing_published"] = doc.get("is_published") is not False
    item["is_popular"] = doc.get("is_popular") is True
    item["images"] = item.get("images") or []
    item["faqs"] = item.get("faqs") or []
    item["alamat"] = item.get("alamat") or {}
    item["meta_data"] = item.get("meta_data") or {}
    return item


def _ctx(request: Request, admin: dict, **extra) -> dict:
    return {"request": request, "admin": admin, **extra}


@router.get("/admin/properties/{slug}/edit", response_class=HTMLResponse)
async def destination_edit_page(request: Request, slug: str, admin: dict = Depends(require_admin)):
    item = await _get_destination(slug)
    return templates.TemplateResponse(
        "admin/destinations/edit.html",
        _ctx(
            request,
            admin,
            title=f"Edit Destination — {item['name']}",
            item=item,
            item_json=json.dumps(item, ensure_ascii=False, default=str),
        ),
    )


@router.get("/admin/properties/{slug}/images", response_class=HTMLResponse)
async def destination_images_page(request: Request, slug: str, admin: dict = Depends(require_admin)):
    item = await _get_destination(slug)
    return templates.TemplateResponse(
        "admin/destinations/images.html",
        _ctx(
            request,
            admin,
            title=f"Destination Images — {item['name']}",
            item=item,
            item_json=json.dumps(item, ensure_ascii=False, default=str),
        ),
    )


@router.get("/admin/properties/{slug}/faqs", response_class=HTMLResponse)
async def destination_faqs_page(request: Request, slug: str, admin: dict = Depends(require_admin)):
    item = await _get_destination(slug)
    return templates.TemplateResponse(
        "admin/destinations/faqs.html",
        _ctx(
            request,
            admin,
            title=f"Destination FAQ — {item['name']}",
            item=item,
            item_json=json.dumps(item, ensure_ascii=False, default=str),
        ),
    )


@router.get("/admin/properties/{slug}/pricing", response_class=HTMLResponse)
async def destination_pricing_page(request: Request, slug: str, admin: dict = Depends(require_admin)):
    item = await _get_destination(slug)
    docs = await get_collection("pricing").find({"target.source": "properties", "target.slug": slug}).to_list(length=200)
    pricing = [_json_safe(doc) for doc in docs]
    pricing.sort(key=lambda row: row.get("sort_order") or 0)
    return templates.TemplateResponse(
        "admin/destinations/pricing.html",
        _ctx(
            request,
            admin,
            title=f"Destination Pricing — {item['name']}",
            item=item,
            pricing=pricing,
            pricing_json=json.dumps(pricing, ensure_ascii=False, default=str),
        ),
    )
