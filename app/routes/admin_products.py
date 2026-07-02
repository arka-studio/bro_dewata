"""
Admin product/property editor routes.

These routes manage marketplace items that can come from either the
`products` or `properties` collection.
"""

from datetime import datetime, timezone
import json
import re
from typing import Any

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app.core.auth import require_admin
from app.core.database import get_collection
from app.services.property_image_service import property_image_path_prefix, upload_property_images
from app.services.r2_storage_service import R2StorageError

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")

VALID_SOURCES = {"products", "properties"}
PRICING_OPTION_TYPES = {"pricing_type", "pricing_model", "unit", "visitor_type", "age_group", "currency"}
DEFAULT_PRICING_OPTIONS = {
    "pricing_type": [
        ("entrance_ticket", "Entrance Ticket", "Admission or entry ticket pricing."),
        ("activity", "Activity", "Activity pricing."),
        ("tour_package", "Tour Package", "Tour package pricing."),
        ("transport", "Transport", "Transport pricing."),
        ("parking", "Parking", "Parking fee pricing."),
        ("guide", "Guide", "Guide fee pricing."),
        ("addon", "Add-on", "Additional add-on pricing."),
        ("meal", "Meal", "Meal pricing."),
        ("custom", "Custom", "Custom pricing."),
    ],
    "pricing_model": [
        ("per_person", "Per Person", ""),
        ("per_group", "Per Group", ""),
        ("per_package", "Per Package", ""),
        ("per_vehicle", "Per Vehicle", ""),
        ("per_km", "Per Kilometer", ""),
        ("fixed_duration", "Fixed Duration", ""),
        ("fixed", "Fixed Price", ""),
    ],
    "unit": [
        ("per_person", "Per Person", ""),
        ("per_child", "Per Child", ""),
        ("per_group", "Per Group", ""),
        ("per_package", "Per Package", ""),
        ("per_vehicle", "Per Vehicle", ""),
        ("per_car", "Per Car", ""),
        ("per_motorbike", "Per Motorbike", ""),
        ("per_hour", "Per Hour", ""),
        ("per_day", "Per Day", ""),
        ("per_km", "Per Kilometer", ""),
    ],
    "visitor_type": [
        ("all", "All Visitors", ""),
        ("domestic", "Domestic", ""),
        ("foreigner", "Foreigner", ""),
        ("local", "Local", ""),
        ("kitas", "KITAS Holder", ""),
    ],
    "age_group": [
        ("all", "All Ages", ""),
        ("adult", "Adult", ""),
        ("child", "Child", ""),
        ("infant", "Infant", ""),
        ("student", "Student", ""),
        ("senior", "Senior", ""),
    ],
    "currency": [
        ("IDR", "Indonesian Rupiah", ""),
        ("USD", "US Dollar", ""),
    ],
}


def _collection_name(source: str) -> str:
    if source not in VALID_SOURCES:
        raise HTTPException(status_code=400, detail="Invalid source.")
    return source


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


async def _get_item(source: str, slug: str) -> dict:
    collection = get_collection(_collection_name(source))
    item = await collection.find_one({"slug": slug})
    if not item:
        raise HTTPException(status_code=404, detail="Item not found.")
    serialized = _serialize(item)
    serialized["is_listing_published"] = item.get("is_published") is not False
    serialized["is_popular"] = item.get("is_popular") is True
    return serialized


def _clean_image_list(images: list[Any]) -> list[str]:
    cleaned = []
    seen = set()
    for image in images:
        url = str(image).strip()
        if not url or url in seen:
            continue
        cleaned.append(url)
        seen.add(url)
    return cleaned


def _clean_text(value: Any) -> str:
    return str(value or "").strip()


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", _clean_text(value).lower()).strip("-")
    return slug or "property"


def _to_float(value: Any) -> float | None:
    text = _clean_text(value)
    if not text:
        return None
    return float(text)


def _to_int(value: Any) -> int | None:
    text = _clean_text(value)
    if not text:
        return None
    return int(text)


def _form_bool(value: Any) -> bool:
    return _clean_text(value).lower() in {"1", "true", "yes", "on", "published"}


def _parse_property_faqs(raw_value: Any) -> list[dict[str, str]]:
    value = _clean_text(raw_value)
    if not value:
        return []
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail="FAQ must be a valid JSON array.") from exc
    if not isinstance(parsed, list):
        raise HTTPException(status_code=400, detail="FAQ must be a JSON array.")

    faqs = []
    for item in parsed:
        if not isinstance(item, dict):
            continue
        question = _clean_text(item.get("question"))
        answer = _clean_text(item.get("answer"))
        if question or answer:
            faqs.append({"question": question, "answer": answer})
    return faqs


def _property_create_form_context(form: dict[str, Any] | None = None, error: str | None = None) -> dict[str, Any]:
    return {
        "form": form or {},
        "error": error,
        "property_types": [
            "tourist_attraction",
            "restaurant",
            "cafe",
            "hotel",
            "villa",
            "beach",
            "temple",
            "waterfall",
            "activity",
            "point_of_interest",
        ],
    }


def _validate_option_type(option_type: str) -> str:
    if option_type not in PRICING_OPTION_TYPES:
        raise HTTPException(status_code=400, detail="Invalid option type.")
    return option_type


async def _pricing_options_grouped() -> dict[str, list[dict]]:
    docs = await get_collection("pricing_options").find({"is_active": True}).sort([("type", 1), ("sort_order", 1), ("label", 1)]).to_list(length=500)
    grouped = {key: [] for key in PRICING_OPTION_TYPES}
    for doc in docs:
        option_type = doc.get("type")
        if option_type in grouped:
            grouped[option_type].append({
                "value": doc.get("value"),
                "label": doc.get("label"),
                "description": doc.get("description"),
            })
    return grouped


async def _validate_pricing_option(option_type: str, value: str) -> None:
    _validate_option_type(option_type)
    exists = await get_collection("pricing_options").find_one({
        "type": option_type,
        "value": value,
        "is_active": True,
    })
    if not exists:
        raise HTTPException(status_code=400, detail=f"Invalid {option_type}")


async def _validate_property_pricing_payload(payload: dict) -> None:
    for option_type in ["pricing_type", "pricing_model", "unit", "visitor_type", "age_group", "currency"]:
        await _validate_pricing_option(option_type, str(payload.get(option_type) or ""))

    min_pax = int(payload.get("min_pax") or 1)
    max_pax = payload.get("max_pax")
    if min_pax < 1:
        raise HTTPException(status_code=400, detail="min_pax must be at least 1")
    if max_pax not in (None, "") and int(max_pax) < min_pax:
        raise HTTPException(status_code=400, detail="max_pax must be greater than or equal to min_pax")

    amount = float(payload.get("amount") or 0)
    discount = payload.get("discount_amount")
    discount_amount = 0 if discount in (None, "") else float(discount)
    if amount < 0 or discount_amount < 0:
        raise HTTPException(status_code=400, detail="amount and discount_amount must be non-negative")
    if amount - discount_amount < 0:
        raise HTTPException(status_code=400, detail="final_amount cannot be negative")


def get_pagination_items(current_page: int, total_pages: int) -> list[int | str]:
    if total_pages <= 7:
        return list(range(1, total_pages + 1))
    if current_page <= 4:
        return [1, 2, 3, 4, "...", total_pages]
    if current_page >= total_pages - 3:
        return [1, "...", total_pages - 3, total_pages - 2, total_pages - 1, total_pages]
    return [1, "...", current_page - 2, current_page - 1, current_page, current_page + 1, current_page + 2, "...", total_pages]


def _thumbnail_for(source: str, item: dict) -> str:
    if source == "products":
        transport = item.get("transport") or {}
        return (
            item.get("cover_url")
            or transport.get("exterior_photo_url")
            or transport.get("interior_photo_url")
            or ""
        )

    images = item.get("images") or []
    return images[0] if images else ""


async def _list_items_for_source(source: str, status_filter: str, popular_filter: str = "all") -> list[dict]:
    collection = get_collection(_collection_name(source))
    query: dict[str, Any] = {}
    if status_filter == "published":
        query["is_published"] = {"$ne": False}
    elif status_filter == "hidden":
        query["is_published"] = False
    if popular_filter == "popular":
        query["is_popular"] = True
    elif popular_filter == "not_popular":
        query["is_popular"] = {"$ne": True}

    docs = await collection.find(query).to_list(length=500)
    items = []
    for doc in docs:
        item = _serialize(doc)
        is_published = doc.get("is_published") is not False
        address = item.get("alamat") or {}
        pricing = item.get("pricing") or {}
        items.append({
            "source": source,
            "slug": item.get("slug"),
            "name": item.get("name") if source == "products" else item.get("nama_tempat"),
            "category": item.get("category_id") if source == "products" else item.get("tipe_produk"),
            "vendor_slug": item.get("vendor_slug"),
            "starting_price": pricing.get("min_charge") or pricing.get("base_price"),
            "location": ", ".join(part for part in [address.get("kabupaten"), address.get("provinsi")] if part),
            "image_count": len(item.get("images") or []),
            "faq_count": len(item.get("faqs") or []),
            "thumbnail": _thumbnail_for(source, item),
            "is_listing_published": is_published,
            "is_popular": item.get("is_popular") is True,
            "updated_at": item.get("updated_at"),
            "edit_href": f"/admin/products/{item.get('slug')}/edit" if source == "products" else f"/admin/properties/{item.get('slug')}/edit",
            "images_href": f"/admin/products/{item.get('slug')}/images" if source == "products" else f"/admin/properties/{item.get('slug')}/images",
            "pricing_href": f"/admin/products/{item.get('slug')}/pricing" if source == "products" else f"/admin/properties/{item.get('slug')}/pricing",
            "faqs_href": f"/admin/properties/{item.get('slug')}/faqs" if source == "properties" else None,
        })
    return items


async def _admin_products_payload(status: str, page: int, limit: int) -> dict:
    if status not in {"all", "published", "hidden"}:
        raise HTTPException(status_code=400, detail="Invalid status filter.")

    products = await _list_items_for_source("products", status)
    properties = await _list_items_for_source("properties", status)
    items = products + properties
    items.sort(key=lambda item: item.get("updated_at") or "", reverse=True)

    total_items = len(items)
    total_pages = max(1, (total_items + limit - 1) // limit)
    current_page = min(page, total_pages)
    start = (current_page - 1) * limit

    counts = {
        "all": len(await _list_items_for_source("products", "all")) + len(await _list_items_for_source("properties", "all")),
        "published": len(await _list_items_for_source("products", "published")) + len(await _list_items_for_source("properties", "published")),
        "hidden": len(await _list_items_for_source("products", "hidden")) + len(await _list_items_for_source("properties", "hidden")),
    }

    return {
        "items": items[start:start + limit],
        "counts": counts,
        "pagination": {
            "page": current_page,
            "limit": limit,
            "total_items": total_items,
            "total_pages": total_pages,
            "has_prev": current_page > 1,
            "has_next": current_page < total_pages,
            "prev_page": current_page - 1,
            "next_page": current_page + 1,
            "start_item": start + 1 if total_items else 0,
            "end_item": min(start + limit, total_items),
            "page_items": get_pagination_items(current_page, total_pages),
        },
    }


async def _admin_collection_payload(source: str, status: str, popular: str, search: str, page: int, limit: int) -> dict:
    if status not in {"all", "published", "hidden"}:
        raise HTTPException(status_code=400, detail="Invalid status filter.")
    if popular not in {"all", "popular", "not_popular"}:
        raise HTTPException(status_code=400, detail="Invalid popular filter.")

    items = await _list_items_for_source(source, status, popular)
    if search:
        needle = search.lower().strip()
        items = [
            item for item in items
            if needle in (item.get("name") or "").lower()
            or needle in (item.get("slug") or "").lower()
        ]
    items.sort(key=lambda item: item.get("updated_at") or "", reverse=True)

    total_items = len(items)
    total_pages = max(1, (total_items + limit - 1) // limit)
    current_page = min(page, total_pages)
    start = (current_page - 1) * limit

    return {
        "items": items[start:start + limit],
        "pagination": {
            "page": current_page,
            "limit": limit,
            "total_items": total_items,
            "total_pages": total_pages,
            "has_prev": current_page > 1,
            "has_next": current_page < total_pages,
            "prev_page": current_page - 1,
            "next_page": current_page + 1,
            "start_item": start + 1 if total_items else 0,
            "end_item": min(start + limit, total_items),
            "page_items": get_pagination_items(current_page, total_pages),
        },
        "counts": {
            "all": len(await _list_items_for_source(source, "all")),
            "published": len(await _list_items_for_source(source, "published")),
            "hidden": len(await _list_items_for_source(source, "hidden")),
            "popular": len(await _list_items_for_source(source, "all", "popular")),
            "not_popular": len(await _list_items_for_source(source, "all", "not_popular")),
        },
    }


async def _update_item_from_payload(request: Request, source: str, slug: str) -> dict:
    collection = get_collection(_collection_name(source))
    existing = await collection.find_one({"slug": slug})
    if not existing:
        raise HTTPException(status_code=404, detail="Item not found.")

    payload = await request.json()
    set_data: dict[str, Any] = {"updated_at": datetime.now(timezone.utc)}
    unset_data: dict[str, str] = {}

    if source == "products":
        for field in ["name", "description", "category_id", "vendor_slug"]:
            if field in payload:
                set_data[field] = str(payload.get(field) or "").strip()

        if "is_published" in payload:
            is_published = bool(payload["is_published"])
            set_data["is_published"] = is_published
            set_data["hidden_at"] = None if is_published else datetime.now(timezone.utc)
            set_data["hidden_reason"] = None if is_published else str(payload.get("hidden_reason") or "duplicate_or_admin_hidden").strip()
        if "is_popular" in payload:
            set_data["is_popular"] = bool(payload["is_popular"])

        if "cover_url" in payload:
            cover_url = str(payload.get("cover_url") or "").strip()
            if cover_url:
                set_data["cover_url"] = cover_url
            else:
                unset_data["cover_url"] = ""

        transport = payload.get("transport") or {}
        for key in ["exterior_photo_url", "interior_photo_url"]:
            if key in transport:
                value = str(transport.get(key) or "").strip()
                path = f"transport.{key}"
                if value:
                    set_data[path] = value
                else:
                    unset_data[path] = ""

    if source == "properties":
        for field in ["nama_tempat", "tipe_produk", "no_telp", "url_website", "jalur_wisata", "konten_halaman_website"]:
            if field in payload:
                set_data[field] = str(payload.get(field) or "").strip()

        address = payload.get("alamat") or {}
        for field in ["detail_jalan", "kecamatan", "kabupaten", "provinsi", "kode_pos", "alamat_lengkap"]:
            if field in address:
                set_data[f"alamat.{field}"] = str(address.get(field) or "").strip()

        meta = payload.get("meta_data") or {}
        if "title" in meta:
            set_data["meta_data.title"] = str(meta.get("title") or "").strip()
        if "description" in meta:
            set_data["meta_data.description"] = str(meta.get("description") or "").strip()

        if "images" in payload:
            set_data["images"] = _clean_image_list(payload.get("images") or [])
        if "faqs" in payload:
            set_data["faqs"] = payload.get("faqs") or []

        if "is_published" in payload:
            is_published = bool(payload["is_published"])
            set_data["is_published"] = is_published
            set_data["hidden_at"] = None if is_published else datetime.now(timezone.utc)
            set_data["hidden_reason"] = None if is_published else str(payload.get("hidden_reason") or "duplicate_or_admin_hidden").strip()

    update_doc: dict[str, Any] = {"$set": set_data}
    if unset_data:
        update_doc["$unset"] = unset_data

    await collection.update_one({"slug": slug}, update_doc)
    updated = await _get_item(source, slug)
    updated["is_popular"] = updated.get("is_popular") is True
    return updated

@router.get("/admin/products", response_class=HTMLResponse)
async def admin_products_list(
    request: Request,
    status: str = Query("all"),
    popular: str = Query("all"),
    search: str = Query(""),
    page: int = Query(1, ge=1),
    limit: int = Query(50, ge=1, le=200),
    admin: dict = Depends(require_admin),
):
    payload = await _admin_collection_payload("products", status, popular, search, page, limit)

    return templates.TemplateResponse(
        "admin/products/list.html",
        {
            "request": request,
            "title": "Admin Products - Bro Dewata Admin",
            "admin": admin,
            "items": payload["items"],
            "current_status": status,
            "current_popular": popular,
            "search": search,
            "kind": "products",
            "pagination": payload["pagination"],
            "counts": payload["counts"],
        },
    )


@router.get("/admin/properties", response_class=HTMLResponse)
async def admin_properties_list(
    request: Request,
    status: str = Query("all"),
    popular: str = Query("all"),
    search: str = Query(""),
    page: int = Query(1, ge=1),
    limit: int = Query(50, ge=1, le=200),
    admin: dict = Depends(require_admin),
):
    payload = await _admin_collection_payload("properties", status, popular, search, page, limit)

    return templates.TemplateResponse(
        "admin/products/list.html",
        {
            "request": request,
            "title": "Admin Properties - Bro Dewata Admin",
            "admin": admin,
            "items": payload["items"],
            "current_status": status,
            "current_popular": popular,
            "search": search,
            "kind": "properties",
            "pagination": payload["pagination"],
            "counts": payload["counts"],
        },
    )


@router.get("/admin/properties/create", response_class=HTMLResponse)
async def create_property_page(request: Request, admin: dict = Depends(require_admin)):
    return templates.TemplateResponse(
        "admin/products/property_create.html",
        {
            "request": request,
            "title": "Create Property - Bro Dewata Admin",
            "admin": admin,
            **_property_create_form_context(),
        },
    )


@router.post("/admin/properties/create", response_class=HTMLResponse)
async def create_property(request: Request, admin: dict = Depends(require_admin)):
    form = await request.form()
    form_values = {key: _clean_text(form.get(key)) for key in form.keys() if key != "image_files"}

    def render_error(message: str, status_code: int = 400) -> HTMLResponse:
        return templates.TemplateResponse(
            "admin/products/property_create.html",
            {
                "request": request,
                "title": "Create Property - Bro Dewata Admin",
                "admin": admin,
                **_property_create_form_context(form_values, message),
            },
            status_code=status_code,
        )

    nama_tempat = _clean_text(form.get("nama_tempat"))
    if not nama_tempat:
        return render_error("Nama tempat wajib diisi.")

    slug = _slugify(_clean_text(form.get("slug")) or nama_tempat)
    tipe_produk = _clean_text(form.get("tipe_produk")) or "tourist_attraction"
    collection = get_collection("properties")
    if await collection.find_one({"slug": slug}):
        return render_error("Slug sudah dipakai. Gunakan slug lain.")

    try:
        longitude = _to_float(form.get("longitude"))
        latitude = _to_float(form.get("latitude"))
        rating = _to_float(form.get("rating"))
        user_ratings_total = _to_int(form.get("user_ratings_total"))
        faqs = _parse_property_faqs(form.get("faqs_json"))
    except (TypeError, ValueError):
        return render_error("Koordinat, rating, dan total review harus berupa angka.")
    except HTTPException as exc:
        return render_error(str(exc.detail))

    manual_images = _clean_image_list(_clean_text(form.get("image_urls")).splitlines())
    image_files = form.getlist("image_files")
    try:
        uploaded_items = await upload_property_images(
            image_files,  # type: ignore[arg-type]
            property_slug=slug,
            start_position=1,
            max_files=12,
        )
    except R2StorageError as exc:
        return render_error(str(exc))

    uploaded_urls = [item["url"] for item in uploaded_items if item.get("url")]
    images = _clean_image_list(uploaded_urls + manual_images)
    cover_url = images[0] if images else ""
    now = datetime.now(timezone.utc)
    status_value = _clean_text(form.get("status")) or "draft"
    is_published = status_value == "published" or _form_bool(form.get("is_published"))

    coordinates = None
    if longitude is not None and latitude is not None:
        coordinates = [longitude, latitude]

    source: dict[str, Any] = {
        "provider": "manual_admin",
        "types": [tipe_produk],
        "primary_type": tipe_produk,
        "place_id": _clean_text(form.get("place_id")),
        "google_maps_url": _clean_text(form.get("google_maps_url")),
        "business_status": _clean_text(form.get("business_status")) or "OPERATIONAL",
    }
    if rating is not None:
        source["rating"] = rating
    if user_ratings_total is not None:
        source["user_ratings_total"] = user_ratings_total

    image_source_mode = "manual_upload" if uploaded_items else "manual_url"
    if uploaded_items and manual_images:
        image_source_mode = "manual_mixed"

    doc: dict[str, Any] = {
        "slug": slug,
        "nama_tempat": nama_tempat,
        "name": nama_tempat,
        "tipe_produk": tipe_produk,
        "category_id": tipe_produk,
        "alamat": {
            "detail_jalan": _clean_text(form.get("detail_jalan")),
            "kecamatan": _clean_text(form.get("kecamatan")),
            "kabupaten": _clean_text(form.get("kabupaten")),
            "provinsi": _clean_text(form.get("provinsi")) or "Bali",
            "kode_pos": _clean_text(form.get("kode_pos")),
            "alamat_lengkap": _clean_text(form.get("alamat_lengkap")),
        },
        "no_telp": _clean_text(form.get("no_telp")),
        "url_website": _clean_text(form.get("url_website")),
        "images": images,
        "jalur_wisata": _clean_text(form.get("jalur_wisata")),
        "konten_halaman_website": _clean_text(form.get("konten_halaman_website")),
        "faqs": faqs,
        "meta_data": {
            "title": _clean_text(form.get("meta_title")) or nama_tempat,
            "description": _clean_text(form.get("meta_description")),
        },
        "mandatory_lock": _form_bool(form.get("mandatory_lock")),
        "status": status_value,
        "source": source,
        "enrichment": {
            "content_status": "manual" if _clean_text(form.get("konten_halaman_website")) else "pending",
            "image_status": "completed" if images else "pending",
            "faq_status": "manual" if faqs else "pending",
            "meta_status": "manual" if _clean_text(form.get("meta_title")) or _clean_text(form.get("meta_description")) else "pending",
            "route_status": "manual" if _clean_text(form.get("jalur_wisata")) else "pending",
            "generated_by": "manual_admin",
            "generated_at": now,
            "image_count": len(images),
            "image_generated_at": now if uploaded_items else None,
            "image_provider": "cloudflare_r2" if uploaded_items else None,
            "image_source_mode": image_source_mode if images else "none",
            "image_items": uploaded_items,
            "image_r2_prefix": property_image_path_prefix(),
        },
        "created_at": now,
        "updated_at": now,
        "cover_url": cover_url,
        "is_published": is_published,
        "rating": rating,
        "user_ratings_total": user_ratings_total,
        "image_attributions": [],
    }

    if coordinates:
        geo = {"type": "Point", "coordinates": coordinates}
        doc["coordinates"] = coordinates
        doc["location"] = geo
        doc["koordinat"] = geo

    await collection.insert_one(doc)
    return RedirectResponse(url=f"/admin/properties/{slug}/edit?created=1", status_code=303)


@router.get("/admin/pricing-options", response_class=HTMLResponse)
async def admin_pricing_options_list(
    request: Request,
    type: str = Query("all"),
    search: str = Query(""),
    admin: dict = Depends(require_admin),
):
    query: dict[str, Any] = {}
    if type != "all":
        query["type"] = _validate_option_type(type)
    if search:
        query["$or"] = [
            {"value": {"$regex": search, "$options": "i"}},
            {"label": {"$regex": search, "$options": "i"}},
        ]
    docs = await get_collection("pricing_options").find(query).sort([("type", 1), ("sort_order", 1), ("label", 1)]).to_list(length=500)
    return templates.TemplateResponse(
        "admin/pricing_options/list.html",
        {
            "request": request,
            "title": "Pricing Options - Bro Dewata Admin",
            "admin": admin,
            "options": [_serialize(doc) for doc in docs],
            "option_types": sorted(PRICING_OPTION_TYPES),
            "current_type": type,
            "search": search,
        },
    )


@router.get("/admin/pricing-options/new", response_class=HTMLResponse)
async def admin_pricing_option_new(request: Request, admin: dict = Depends(require_admin)):
    return templates.TemplateResponse(
        "admin/pricing_options/form.html",
        {
            "request": request,
            "title": "New Pricing Option",
            "admin": admin,
            "option": None,
            "option_types": sorted(PRICING_OPTION_TYPES),
        },
    )


@router.get("/admin/pricing-options/{option_id}/edit", response_class=HTMLResponse)
async def admin_pricing_option_edit(option_id: str, request: Request, admin: dict = Depends(require_admin)):
    doc = await get_collection("pricing_options").find_one({"_id": ObjectId(option_id)})
    if not doc:
        raise HTTPException(status_code=404, detail="Pricing option not found.")
    return templates.TemplateResponse(
        "admin/pricing_options/form.html",
        {
            "request": request,
            "title": "Edit Pricing Option",
            "admin": admin,
            "option": _serialize(doc),
            "option_types": sorted(PRICING_OPTION_TYPES),
        },
    )


@router.get("/admin/products/{slug}/edit", response_class=HTMLResponse)
async def edit_product(
    request: Request,
    slug: str,
    admin: dict = Depends(require_admin),
):
    item = await _get_item("products", slug)
    return templates.TemplateResponse(
        "admin/products/edit.html",
        {
            "request": request,
            "title": f"Edit Product - {item.get('name', slug)}",
            "admin": admin,
            "source": "products",
            "item": item,
            "item_json": json.dumps(item),
        },
    )


@router.get("/admin/properties/{slug}/edit", response_class=HTMLResponse)
async def edit_property(
    request: Request,
    slug: str,
    admin: dict = Depends(require_admin),
):
    item = await _get_item("properties", slug)
    return templates.TemplateResponse(
        "admin/products/edit.html",
        {
            "request": request,
            "title": f"Edit Property - {item.get('nama_tempat', slug)}",
            "admin": admin,
            "source": "properties",
            "item": item,
            "item_json": json.dumps(item),
        },
    )


@router.get("/admin/products/{source}/{slug}/edit", response_class=HTMLResponse)
async def edit_marketplace_item(
    request: Request,
    source: str,
    slug: str,
    admin: dict = Depends(require_admin),
):
    if source == "products":
        return RedirectResponse(url=f"/admin/products/{slug}/edit", status_code=307)
    if source == "properties":
        return RedirectResponse(url=f"/admin/properties/{slug}/edit", status_code=307)
    raise HTTPException(status_code=400, detail="Invalid source.")


@router.get("/admin/products/products/{slug}/pricing", response_class=HTMLResponse)
async def legacy_edit_product_pricing(
    slug: str,
    admin: dict = Depends(require_admin),
):
    return RedirectResponse(url=f"/admin/products/{slug}/pricing", status_code=307)


@router.get("/admin/products/properties/{slug}/pricing", response_class=HTMLResponse)
async def legacy_edit_property_pricing(
    slug: str,
    admin: dict = Depends(require_admin),
):
    return RedirectResponse(url=f"/admin/properties/{slug}/pricing", status_code=307)


@router.get("/admin/products/{slug}/pricing", response_class=HTMLResponse)
async def edit_product_pricing(
    request: Request,
    slug: str,
    admin: dict = Depends(require_admin),
):
    product = await _get_item("products", slug)
    return templates.TemplateResponse(
        "admin/products/pricing.html",
        {
            "request": request,
            "title": f"Product Pricing - {product.get('name', slug)}",
            "admin": admin,
            "product": product,
            "pricing": product.get("pricing") or {},
        },
    )


@router.get("/admin/products/{slug}/images", response_class=HTMLResponse)
async def edit_product_images(
    request: Request,
    slug: str,
    admin: dict = Depends(require_admin),
):
    product = await _get_item("products", slug)
    return templates.TemplateResponse(
        "admin/products/images.html",
        {
            "request": request,
            "title": f"Product Images - {product.get('name', slug)}",
            "admin": admin,
            "source": "products",
            "item": product,
            "item_json": json.dumps(product),
        },
    )


@router.get("/admin/properties/{slug}/images", response_class=HTMLResponse)
async def edit_property_images(
    request: Request,
    slug: str,
    admin: dict = Depends(require_admin),
):
    prop = await _get_item("properties", slug)
    return templates.TemplateResponse(
        "admin/products/images.html",
        {
            "request": request,
            "title": f"Property Images - {prop.get('nama_tempat', slug)}",
            "admin": admin,
            "source": "properties",
            "item": prop,
            "item_json": json.dumps(prop),
        },
    )


@router.get("/admin/properties/{slug}/faqs", response_class=HTMLResponse)
async def edit_property_faqs(
    request: Request,
    slug: str,
    admin: dict = Depends(require_admin),
):
    prop = await _get_item("properties", slug)
    return templates.TemplateResponse(
        "admin/products/faqs.html",
        {
            "request": request,
            "title": f"Property FAQ - {prop.get('nama_tempat', slug)}",
            "admin": admin,
            "item": prop,
            "item_json": json.dumps(prop),
        },
    )


@router.get("/admin/properties/{slug}/pricing", response_class=HTMLResponse)
async def edit_property_pricing(
    request: Request,
    slug: str,
    admin: dict = Depends(require_admin),
):
    prop = await _get_item("properties", slug)
    pricing_docs = await get_collection("pricing").find({"target.source": "properties", "target.slug": slug}).to_list(length=200)
    pricing = [_serialize(doc) for doc in pricing_docs]
    pricing.sort(key=lambda item: item.get("sort_order") or 0)
    return templates.TemplateResponse(
        "admin/products/property_pricing.html",
        {
            "request": request,
            "title": f"Property Pricing - {prop.get('nama_tempat', slug)}",
            "admin": admin,
            "item": prop,
            "pricing": pricing,
            "pricing_json": json.dumps(pricing),
        },
    )


@router.get("/api/admin/products/{slug}/pricing")
async def get_product_pricing_api_new(
    slug: str,
    admin: dict = Depends(require_admin),
):
    product = await _get_item("products", slug)
    return {
        "name": product.get("name"),
        "slug": product.get("slug"),
        "category_id": product.get("category_id"),
        "pricing": product.get("pricing") or {},
    }


@router.patch("/api/admin/products/{slug}/pricing")
async def update_product_pricing_api_new(
    request: Request,
    slug: str,
    admin: dict = Depends(require_admin),
):
    collection = get_collection("products")
    existing = await collection.find_one({"slug": slug})
    if not existing:
        raise HTTPException(status_code=404, detail="Item not found.")

    payload = await request.json()
    pricing_payload = payload.get("pricing") or payload

    def optional_number(key: str) -> float | None:
        value = pricing_payload.get(key)
        if value in (None, ""):
            return None
        return float(value)

    pricing = {
        "currency": str(pricing_payload.get("currency") or "IDR").strip().upper()[:3],
        "base_price": optional_number("base_price") or 0,
        "discount_pct": optional_number("discount_pct") or 0,
        "price_per_km": optional_number("price_per_km"),
        "min_charge": optional_number("min_charge"),
        "price_6h": optional_number("price_6h"),
        "price_10h": optional_number("price_10h"),
        "price_12h": optional_number("price_12h"),
    }

    await collection.update_one(
        {"slug": slug},
        {"$set": {"pricing": pricing, "updated_at": datetime.now(timezone.utc)}},
    )
    return await get_product_pricing_api_new(slug, admin)


@router.get("/api/admin/products/{slug}")
async def get_product_api(
    slug: str,
    admin: dict = Depends(require_admin),
):
    return await _get_item("products", slug)


@router.get("/api/admin/properties/{slug}")
async def get_property_api(
    slug: str,
    admin: dict = Depends(require_admin),
):
    return await _get_item("properties", slug)


@router.patch("/api/admin/products/{slug}")
async def update_product_api(
    request: Request,
    slug: str,
    admin: dict = Depends(require_admin),
):
    return await _update_item_from_payload(request, "products", slug)


@router.patch("/api/admin/properties/{slug}")
async def update_property_api(
    request: Request,
    slug: str,
    admin: dict = Depends(require_admin),
):
    return await _update_item_from_payload(request, "properties", slug)


@router.get("/api/admin/products/{slug}/images")
async def get_product_images_api(slug: str, admin: dict = Depends(require_admin)):
    product = await _get_item("products", slug)
    return {
        "cover_url": product.get("cover_url"),
        "transport": product.get("transport") or {},
    }


@router.patch("/api/admin/products/{slug}/images")
async def update_product_images_api(request: Request, slug: str, admin: dict = Depends(require_admin)):
    return await _update_item_from_payload(request, "products", slug)


@router.get("/api/admin/properties/{slug}/images")
async def get_property_images_api(slug: str, admin: dict = Depends(require_admin)):
    prop = await _get_item("properties", slug)
    return {"images": prop.get("images") or []}


@router.patch("/api/admin/properties/{slug}/images")
async def update_property_images_api(request: Request, slug: str, admin: dict = Depends(require_admin)):
    payload = await request.json()
    collection = get_collection("properties")
    existing = await collection.find_one({"slug": slug})
    if not existing:
        raise HTTPException(status_code=404, detail="Item not found.")
    await collection.update_one(
        {"slug": slug},
        {"$set": {"images": _clean_image_list(payload.get("images") or []), "updated_at": datetime.now(timezone.utc)}},
    )
    return await get_property_images_api(slug, admin)


@router.get("/api/admin/properties/{slug}/faqs")
async def get_property_faqs_api(slug: str, admin: dict = Depends(require_admin)):
    prop = await _get_item("properties", slug)
    return {"faqs": prop.get("faqs") or []}


@router.patch("/api/admin/properties/{slug}/faqs")
async def update_property_faqs_api(request: Request, slug: str, admin: dict = Depends(require_admin)):
    payload = await request.json()
    collection = get_collection("properties")
    existing = await collection.find_one({"slug": slug})
    if not existing:
        raise HTTPException(status_code=404, detail="Item not found.")
    faqs = []
    for faq in payload.get("faqs") or []:
        question = str((faq or {}).get("question") or "").strip()
        answer = str((faq or {}).get("answer") or "").strip()
        if question or answer:
            faqs.append({"question": question, "answer": answer})
    await collection.update_one(
        {"slug": slug},
        {"$set": {"faqs": faqs, "updated_at": datetime.now(timezone.utc)}},
    )
    return {"faqs": faqs}


@router.get("/api/admin/properties/{slug}/pricing")
async def list_property_pricing_api(slug: str, admin: dict = Depends(require_admin)):
    docs = await get_collection("pricing").find({"target.source": "properties", "target.slug": slug}).to_list(length=200)
    items = [_serialize(doc) for doc in docs]
    items.sort(key=lambda item: item.get("sort_order") or 0)
    return {"items": items}


@router.post("/api/admin/properties/{slug}/pricing")
async def create_property_pricing_api(request: Request, slug: str, admin: dict = Depends(require_admin)):
    prop = await get_collection("properties").find_one({"slug": slug})
    if not prop:
        raise HTTPException(status_code=404, detail="Property not found.")
    payload = await request.json()
    await _validate_property_pricing_payload(payload)
    amount = float(payload.get("amount") or 0)
    discount = payload.get("discount_amount")
    discount_amount = None if discount in (None, "") else float(discount)
    final_amount = amount - (discount_amount or 0)
    now = datetime.now(timezone.utc)
    pricing_slug = payload.get("slug") or str(payload.get("name") or "new-pricing").lower().replace(" ", "-")
    if await get_collection("pricing").find_one({"target.source": "properties", "target.slug": slug, "slug": pricing_slug}):
        raise HTTPException(status_code=400, detail="Duplicate pricing slug for this property")
    doc = {
        "target": {"source": "properties", "id": str(prop.get("_id")), "slug": slug, "name": prop.get("nama_tempat")},
        "pricing_type": payload.get("pricing_type") or "entrance_ticket",
        "pricing_model": payload.get("pricing_model") or "per_person",
        "name": payload.get("name") or "New Pricing",
        "slug": pricing_slug,
        "currency": payload.get("currency") or "IDR",
        "amount": amount,
        "discount_amount": discount_amount,
        "final_amount": final_amount,
        "unit": payload.get("unit") or "per_person",
        "visitor_type": payload.get("visitor_type") or "all",
        "age_group": payload.get("age_group") or "adult",
        "min_pax": int(payload.get("min_pax") or 1),
        "max_pax": int(payload["max_pax"]) if payload.get("max_pax") not in (None, "") else None,
        "includes": payload.get("includes") or [],
        "excludes": payload.get("excludes") or [],
        "conditions": payload.get("conditions") or [],
        "is_active": bool(payload.get("is_active", True)),
        "sort_order": int(payload.get("sort_order") or 1),
        "created_at": now,
        "updated_at": now,
    }
    result = await get_collection("pricing").insert_one(doc)
    doc["_id"] = result.inserted_id
    return _serialize(doc)


@router.patch("/api/admin/properties/{slug}/pricing/{pricing_id}")
async def update_property_pricing_api(request: Request, slug: str, pricing_id: str, admin: dict = Depends(require_admin)):
    payload = await request.json()
    current = await get_collection("pricing").find_one({"_id": ObjectId(pricing_id), "target.slug": slug})
    if not current:
        raise HTTPException(status_code=404, detail="Pricing not found.")
    validation_payload = {**current, **payload}
    await _validate_property_pricing_payload(validation_payload)
    set_data = {key: value for key, value in payload.items() if key not in {"_id", "target", "created_at"}}
    if "amount" in set_data:
        set_data["amount"] = float(set_data["amount"] or 0)
    if "discount_amount" in set_data:
        set_data["discount_amount"] = None if set_data["discount_amount"] in (None, "") else float(set_data["discount_amount"])
    if "amount" in set_data or "discount_amount" in set_data:
        amount = set_data.get("amount", current.get("amount", 0))
        discount_amount = set_data.get("discount_amount", current.get("discount_amount"))
        set_data["final_amount"] = amount - (discount_amount or 0)
    set_data["updated_at"] = datetime.now(timezone.utc)
    await get_collection("pricing").update_one({"_id": ObjectId(pricing_id), "target.slug": slug}, {"$set": set_data})
    return await list_property_pricing_api(slug, admin)


@router.delete("/api/admin/properties/{slug}/pricing/{pricing_id}")
async def disable_property_pricing_api(slug: str, pricing_id: str, admin: dict = Depends(require_admin)):
    await get_collection("pricing").update_one(
        {"_id": ObjectId(pricing_id), "target.slug": slug},
        {"$set": {"is_active": False, "updated_at": datetime.now(timezone.utc)}},
    )
    return {"ok": True}


@router.get("/api/admin/products/{source}/{slug}")
async def get_marketplace_item_api(
    source: str,
    slug: str,
    admin: dict = Depends(require_admin),
):
    return await _get_item(source, slug)


@router.get("/api/admin/products/products/{slug}/pricing")
async def get_product_pricing_api(
    slug: str,
    admin: dict = Depends(require_admin),
):
    product = await _get_item("products", slug)
    return {
        "name": product.get("name"),
        "slug": product.get("slug"),
        "category_id": product.get("category_id"),
        "pricing": product.get("pricing") or {},
    }


@router.patch("/api/admin/products/products/{slug}/pricing")
async def update_product_pricing_api(
    request: Request,
    slug: str,
    admin: dict = Depends(require_admin),
):
    collection = get_collection("products")
    existing = await collection.find_one({"slug": slug})
    if not existing:
        raise HTTPException(status_code=404, detail="Item not found.")

    payload = await request.json()
    pricing_payload = payload.get("pricing") or payload

    def optional_number(key: str) -> float | None:
        value = pricing_payload.get(key)
        if value in (None, ""):
            return None
        return float(value)

    pricing = {
        "currency": str(pricing_payload.get("currency") or "IDR").strip().upper()[:3],
        "base_price": optional_number("base_price") or 0,
        "discount_pct": optional_number("discount_pct") or 0,
        "price_per_km": optional_number("price_per_km"),
        "min_charge": optional_number("min_charge"),
        "price_6h": optional_number("price_6h"),
        "price_10h": optional_number("price_10h"),
        "price_12h": optional_number("price_12h"),
    }

    await collection.update_one(
        {"slug": slug},
        {"$set": {"pricing": pricing, "updated_at": datetime.now(timezone.utc)}},
    )

    product = await _get_item("products", slug)
    return {
        "name": product.get("name"),
        "slug": product.get("slug"),
        "category_id": product.get("category_id"),
        "pricing": product.get("pricing") or {},
    }


@router.get("/api/admin/products")
async def list_marketplace_items_api(
    status: str = Query("all"),
    popular: str = Query("all"),
    search: str = Query(""),
    page: int = Query(1, ge=1),
    limit: int = Query(50, ge=1, le=200),
    admin: dict = Depends(require_admin),
):
    return await _admin_collection_payload("products", status, popular, search, page, limit)


@router.get("/api/admin/properties")
async def list_properties_api(
    status: str = Query("all"),
    popular: str = Query("all"),
    search: str = Query(""),
    page: int = Query(1, ge=1),
    limit: int = Query(50, ge=1, le=200),
    admin: dict = Depends(require_admin),
):
    return await _admin_collection_payload("properties", status, popular, search, page, limit)


@router.get("/api/admin/pricing-options/grouped")
async def pricing_options_grouped_api(admin: dict = Depends(require_admin)):
    return await _pricing_options_grouped()


@router.get("/api/admin/pricing-options")
async def list_pricing_options_api(
    type: str = Query("all"),
    search: str = Query(""),
    admin: dict = Depends(require_admin),
):
    query: dict[str, Any] = {}
    if type != "all":
        query["type"] = _validate_option_type(type)
    if search:
        query["$or"] = [
            {"value": {"$regex": search, "$options": "i"}},
            {"label": {"$regex": search, "$options": "i"}},
        ]
    docs = await get_collection("pricing_options").find(query).sort([("type", 1), ("sort_order", 1), ("label", 1)]).to_list(length=500)
    return {"items": [_serialize(doc) for doc in docs]}


@router.post("/api/admin/pricing-options")
async def create_pricing_option_api(request: Request, admin: dict = Depends(require_admin)):
    payload = await request.json()
    option_type = _validate_option_type(str(payload.get("type") or ""))
    value = str(payload.get("value") or "").strip()
    if not re.fullmatch(r"[a-z0-9]+(?:_[a-z0-9]+)*", value):
        raise HTTPException(status_code=400, detail="value must be lowercase snake_case")
    label = str(payload.get("label") or "").strip()
    if not label:
        raise HTTPException(status_code=400, detail="label is required")
    now = datetime.now(timezone.utc)
    doc = {
        "type": option_type,
        "value": value,
        "label": label,
        "description": str(payload.get("description") or "").strip(),
        "is_active": bool(payload.get("is_active", True)),
        "sort_order": int(payload.get("sort_order") or 0),
        "created_at": now,
        "updated_at": now,
    }
    try:
        result = await get_collection("pricing_options").insert_one(doc)
    except Exception:
        raise HTTPException(status_code=400, detail="Duplicate type/value option")
    doc["_id"] = result.inserted_id
    return _serialize(doc)


@router.get("/api/admin/pricing-options/{option_id}")
async def get_pricing_option_api(option_id: str, admin: dict = Depends(require_admin)):
    doc = await get_collection("pricing_options").find_one({"_id": ObjectId(option_id)})
    if not doc:
        raise HTTPException(status_code=404, detail="Pricing option not found.")
    return _serialize(doc)


@router.patch("/api/admin/pricing-options/{option_id}")
async def update_pricing_option_api(option_id: str, request: Request, admin: dict = Depends(require_admin)):
    payload = await request.json()
    set_data: dict[str, Any] = {"updated_at": datetime.now(timezone.utc)}
    if "type" in payload:
        set_data["type"] = _validate_option_type(str(payload.get("type") or ""))
    if "value" in payload:
        value = str(payload.get("value") or "").strip()
        if not re.fullmatch(r"[a-z0-9]+(?:_[a-z0-9]+)*", value):
            raise HTTPException(status_code=400, detail="value must be lowercase snake_case")
        set_data["value"] = value
    if "label" in payload:
        label = str(payload.get("label") or "").strip()
        if not label:
            raise HTTPException(status_code=400, detail="label is required")
        set_data["label"] = label
    if "description" in payload:
        set_data["description"] = str(payload.get("description") or "").strip()
    if "is_active" in payload:
        set_data["is_active"] = bool(payload.get("is_active"))
    if "sort_order" in payload:
        set_data["sort_order"] = int(payload.get("sort_order") or 0)
    try:
        result = await get_collection("pricing_options").update_one({"_id": ObjectId(option_id)}, {"$set": set_data})
    except Exception:
        raise HTTPException(status_code=400, detail="Duplicate type/value option")
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Pricing option not found.")
    return await get_pricing_option_api(option_id, admin)


@router.patch("/api/admin/products/{source}/{slug}")
async def update_marketplace_item_api(
    request: Request,
    source: str,
    slug: str,
    admin: dict = Depends(require_admin),
):
    collection = get_collection(_collection_name(source))
    existing = await collection.find_one({"slug": slug})
    if not existing:
        raise HTTPException(status_code=404, detail="Item not found.")

    payload = await request.json()
    set_data: dict[str, Any] = {"updated_at": datetime.now(timezone.utc)}
    unset_data: dict[str, str] = {}

    if source == "products":
        for field in ["name", "description", "category_id", "vendor_slug"]:
            if field in payload:
                set_data[field] = str(payload.get(field) or "").strip()

        if "is_published" in payload:
            is_published = bool(payload["is_published"])
            set_data["is_published"] = is_published
            if is_published:
                set_data["hidden_at"] = None
                set_data["hidden_reason"] = None
            else:
                set_data["hidden_at"] = datetime.now(timezone.utc)
                set_data["hidden_reason"] = str(payload.get("hidden_reason") or "duplicate_or_admin_hidden").strip()

        if "cover_url" in payload:
            cover_url = str(payload.get("cover_url") or "").strip()
            if cover_url:
                set_data["cover_url"] = cover_url
            else:
                unset_data["cover_url"] = ""

        transport = payload.get("transport") or {}
        for key in ["exterior_photo_url", "interior_photo_url"]:
            if key in transport:
                value = str(transport.get(key) or "").strip()
                path = f"transport.{key}"
                if value:
                    set_data[path] = value
                else:
                    unset_data[path] = ""

    if source == "properties":
        for field in ["nama_tempat", "tipe_produk", "no_telp", "url_website", "jalur_wisata", "konten_halaman_website"]:
            if field in payload:
                set_data[field] = str(payload.get(field) or "").strip()

        address = payload.get("alamat") or {}
        if "alamat_lengkap" in address:
            set_data["alamat.alamat_lengkap"] = str(address.get("alamat_lengkap") or "").strip()

        meta = payload.get("meta_data") or {}
        if "title" in meta:
            set_data["meta_data.title"] = str(meta.get("title") or "").strip()
        if "description" in meta:
            set_data["meta_data.description"] = str(meta.get("description") or "").strip()

        if "images" in payload:
            set_data["images"] = _clean_image_list(payload.get("images") or [])

        if "is_published" in payload:
            is_published = bool(payload["is_published"])
            set_data["is_published"] = is_published
            if is_published:
                set_data["hidden_at"] = None
                set_data["hidden_reason"] = None
            else:
                set_data["hidden_at"] = datetime.now(timezone.utc)
                set_data["hidden_reason"] = str(payload.get("hidden_reason") or "duplicate_or_admin_hidden").strip()

    update_doc: dict[str, Any] = {"$set": set_data}
    if unset_data:
        update_doc["$unset"] = unset_data

    await collection.update_one({"slug": slug}, update_doc)
    return await _get_item(source, slug)
