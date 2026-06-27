from datetime import datetime, timezone
import re
from bson import ObjectId
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app.core.auth import require_admin
from app.core.database import get_collection
from app.services.image_engine import image_engine

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")

PRODUCT_CATEGORIES = ["vehicle_unit", "activity", "other"]
PRICE_TYPES = ["per_day", "per_hour", "per_trip", "per_person", "per_package", "fixed"]
PRODUCT_STATUSES = ["active", "draft", "hidden"]
PRODUCT_TYPES = ["vehicle_unit", "activity", "other"]


def slugify(value):
    return re.sub(r"[^a-z0-9]+", "-", (value or "").lower()).strip("-") or "product"


def clean(value):
    if value is None:
        return None
    value = str(value).strip()
    return value or None


def as_bool(value):
    return str(value).lower() in {"1", "true", "yes", "on"}


def as_float(value):
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0


def as_int(value):
    try:
        return int(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


def split_lines(value):
    return [line.strip() for line in (value or "").splitlines() if line.strip()]


def image_src(path):
    if not path:
        return None
    if str(path).startswith(("http://", "https://", "/")):
        return path
    return f"/{path}"


def normal_product_type(value):
    value = (value or "vehicle_unit").strip().lower()
    return value if value in PRODUCT_TYPES else "other"


def normal_category(value):
    value = (value or "vehicle_unit").strip().lower()
    if value in {"car_rental", "airport_transfer", "private_transport", "private_drop_off"}:
        return "vehicle_unit"
    return value if value in PRODUCT_CATEGORIES else "other"


def normal_status(value):
    value = (value or "draft").strip().lower()
    return value if value in PRODUCT_STATUSES else "draft"


def doc_status(doc):
    value = str(doc.get("status") or "").lower()
    if value in PRODUCT_STATUSES:
        return value
    return "active" if doc.get("is_published") is not False else "hidden"


def serialize_doc(doc):
    out = {}
    for key, value in doc.items():
        if isinstance(value, ObjectId):
            out[key] = str(value)
        elif isinstance(value, datetime):
            out[key] = value.isoformat()
        else:
            out[key] = value
    return out


def base_price(doc):
    if doc.get("base_price") not in (None, ""):
        return as_float(doc.get("base_price"))
    pricing = doc.get("pricing") or {}
    for key in ["base_price", "min_charge", "price_6h", "price_10h", "price_12h"]:
        if pricing.get(key) not in (None, ""):
            return as_float(pricing.get(key))
    return 0


async def load_vendors():
    docs = await get_collection("vendors").find({}).sort("name", 1).to_list(length=500)
    return [{"_id": str(d.get("_id")), "slug": d.get("slug"), "name": d.get("name") or d.get("slug"), "status": d.get("status") or ("active" if d.get("is_active") else "pending")} for d in docs]


async def load_transport_tiers():
    docs = await get_collection("master_tiers").find({"is_active": {"$ne": False}}).sort("sort_order", 1).to_list(length=100)
    tiers = []
    for doc in docs:
        item = serialize_doc(doc)
        item["id"] = item.get("id") or item.get("id_slug") or item.get("_id")
        item["label"] = item.get("label") or item.get("name") or item.get("id")
        item["pricing"] = item.get("pricing") or {}
        item["capacity"] = item.get("capacity") or {}
        tiers.append(item)
    return tiers


def vendor_map(vendors):
    return {v.get("slug"): v for v in vendors if v.get("slug")}


def prepare_product(doc, vendors_by_slug):
    item = serialize_doc(doc)
    category = normal_category(item.get("category") or item.get("category_id") or item.get("product_type"))
    product_type = normal_product_type(item.get("product_type") or category)
    price = base_price(item)
    pricing = item.get("pricing") or {}
    status = doc_status(item)
    capacity = item.get("capacity") or {}
    attrs = item.get("attributes") or {}
    transport_services = item.get("transport_services") or {}
    vendor = vendors_by_slug.get(item.get("vendor_slug")) or {}
    cover_url = item.get("cover_url") or ((item.get("images") or [None])[0])
    item.update({
        "product_type": product_type,
        "category": category,
        "category_id": category,
        "tier_id": item.get("tier_id") or item.get("tier") or attrs.get("tier_id"),
        "transport_services": transport_services,
        "airport_transfer_enabled": transport_services.get("airport_transfer") is True,
        "private_drop_off_enabled": transport_services.get("private_drop_off") is True,
        "status": status,
        "base_price": price,
        "currency": str(item.get("currency") or pricing.get("currency") or "IDR").upper(),
        "price_type": item.get("price_type") or pricing.get("unit") or "fixed",
        "public_visibility": bool(item.get("public_visibility")),
        "featured": bool(item.get("featured") or item.get("is_popular")),
        "vendor_name": item.get("vendor_name") or vendor.get("name") or item.get("vendor_slug") or "-",
        "cover_src": image_src(cover_url),
        "passengers": capacity.get("passengers") or capacity.get("max_pax") if isinstance(capacity, dict) else None,
        "luggage": capacity.get("luggage") or capacity.get("max_luggage") if isinstance(capacity, dict) else None,
        "brand": attrs.get("brand") if isinstance(attrs, dict) else None,
        "model": attrs.get("model") if isinstance(attrs, dict) else None,
        "transmission": attrs.get("transmission") if isinstance(attrs, dict) else None,
        "year": attrs.get("year") if isinstance(attrs, dict) else None,
        "with_driver": bool(attrs.get("with_driver")) if isinstance(attrs, dict) else False,
        "self_drive": bool(attrs.get("self_drive")) if isinstance(attrs, dict) else False,
        "included_text": "\n".join(item.get("included") or []),
        "excluded_text": "\n".join(item.get("excluded") or []),
        "images_text": "\n".join(item.get("images") or []),
    })
    return item


def ctx(request, admin, **extra):
    return {"request": request, "admin": admin, "product_categories": PRODUCT_CATEGORIES, "product_types": PRODUCT_TYPES, "price_types": PRICE_TYPES, "product_statuses": PRODUCT_STATUSES, **extra}


async def next_slug(collection, value, current=None):
    base = slugify(value)
    candidate = base
    counter = 2
    while True:
        found = await collection.find_one({"slug": candidate})
        if not found or (current and found.get("slug") == current):
            return candidate
        candidate = f"{base}-{counter}"
        counter += 1


def list_query(q, vendor, category, status, visibility, featured):
    query = {}
    ands = []
    if q.strip():
        rx = {"$regex": re.escape(q.strip()), "$options": "i"}
        ands.append({"$or": [{"name": rx}, {"slug": rx}, {"vendor_slug": rx}, {"vendor_name": rx}]})
    if vendor != "all":
        query["vendor_slug"] = vendor
    if category != "all":
        if category == "vehicle_unit":
            ands.append({"$or": [{"product_type": "vehicle_unit"}, {"category": "vehicle_unit"}, {"category_id": "vehicle_unit"}, {"category": {"$in": ["car_rental", "airport_transfer", "private_transport"]}}]})
        else:
            ands.append({"$or": [{"product_type": category}, {"category": category}, {"category_id": category}]})
    if status == "active":
        ands.append({"$or": [{"status": "active"}, {"is_published": {"$ne": False}}]})
    elif status == "hidden":
        ands.append({"$or": [{"status": "hidden"}, {"is_published": False}]})
    elif status == "draft":
        query["status"] = "draft"
    if visibility == "public":
        query["public_visibility"] = True
    elif visibility == "internal":
        ands.append({"$or": [{"public_visibility": False}, {"public_visibility": {"$exists": False}}]})
    if featured == "yes":
        ands.append({"$or": [{"featured": True}, {"is_popular": True}]})
    elif featured == "no":
        ands.append({"featured": {"$ne": True}, "is_popular": {"$ne": True}})
    if ands:
        query["$and"] = ands
    return query


async def build_doc(existing, form, cover_image):
    products = get_collection("products")
    final_slug = slugify(form["slug"] or form["name"])
    if not existing or final_slug != existing.get("slug"):
        final_slug = await next_slug(products, final_slug, existing.get("slug") if existing else None)
    vendor = await get_collection("vendors").find_one({"slug": form["vendor_slug"]}) if form["vendor_slug"] else None
    product_type = normal_product_type(form.get("product_type"))
    category = "vehicle_unit" if product_type == "vehicle_unit" else normal_category(form.get("category") or product_type)
    status = normal_status(form["status"])
    price = as_float(form.get("base_price"))
    cover_url = existing.get("cover_url") if existing else None
    images = split_lines(form["images"])
    if cover_image and cover_image.filename:
        cover_url = await image_engine.process(file=cover_image, slug=f"{final_slug}-cover")
    if cover_url and cover_url not in images:
        images.insert(0, cover_url)
    transport_services = {
        "airport_transfer": as_bool(form.get("airport_transfer_enabled")),
        "private_drop_off": as_bool(form.get("private_drop_off_enabled")),
    }
    attrs = {
        "brand": clean(form.get("brand")),
        "model": clean(form.get("model")),
        "transmission": clean(form.get("transmission")),
        "year": as_int(form.get("year")),
    }
    attrs = {k: v for k, v in attrs.items() if v not in (None, "")}
    return {
        "name": form["name"].strip(),
        "slug": final_slug,
        "vendor_slug": form["vendor_slug"],
        "vendor_id": str(vendor.get("_id")) if vendor else None,
        "vendor_name": vendor.get("name") if vendor else form["vendor_slug"],
        "product_type": product_type,
        "category": category,
        "category_id": category,
        "tier_id": clean(form.get("tier_id")) if product_type == "vehicle_unit" else None,
        "transport_services": transport_services if product_type == "vehicle_unit" else {},
        "short_description": clean(form["short_description"]),
        "description": clean(form["description"]),
        "base_price": price,
        "price_type": form["price_type"],
        "currency": (form["currency"] or "IDR").upper()[:3],
        "duration": clean(form["duration"]),
        "capacity": {"passengers": as_int(form["passengers"]), "luggage": as_int(form["luggage"]), "max_pax": as_int(form["passengers"]), "max_luggage": as_int(form["luggage"])},
        "attributes": attrs,
        "included": split_lines(form["included"]),
        "excluded": split_lines(form["excluded"]),
        "status": status,
        "is_published": status == "active",
        "hidden_at": None if status == "active" else datetime.now(timezone.utc),
        "public_visibility": as_bool(form["public_visibility"]),
        "featured": as_bool(form["featured"]),
        "is_popular": as_bool(form["featured"]),
        "cover_url": cover_url,
        "images": images,
        "pricing": {"currency": (form["currency"] or "IDR").upper()[:3], "base_price": price, "unit": form["price_type"]},
        "internal_notes": clean(form["internal_notes"]),
        "updated_at": datetime.now(timezone.utc),
        **({"created_at": datetime.now(timezone.utc)} if not existing else {}),
    }, final_slug


@router.get("/admin/products", response_class=HTMLResponse)
async def products_list(request: Request, q: str = Query(""), vendor: str = Query("all"), category: str = Query("all"), status: str = Query("all"), visibility: str = Query("all"), featured: str = Query("all"), admin: dict = Depends(require_admin)):
    vendors = await load_vendors()
    docs = await get_collection("products").find(list_query(q, vendor, category, status, visibility, featured)).sort("updated_at", -1).to_list(length=500)
    products = [prepare_product(doc, vendor_map(vendors)) for doc in docs]
    col = get_collection("products")
    stats = {"total": await col.count_documents({}), "active": await col.count_documents({"$or": [{"status": "active"}, {"is_published": {"$ne": False}}]}), "draft": await col.count_documents({"status": "draft"}), "public": await col.count_documents({"public_visibility": True})}
    return templates.TemplateResponse("admin/vendor_products/list.html", ctx(request, admin, title="Vendor Products", products=products, vendors=vendors, stats=stats, current_q=q, current_vendor=vendor, current_category=category, current_status=status, current_visibility=visibility, current_featured=featured))


@router.get("/admin/products/create", response_class=HTMLResponse)
async def product_create_page(request: Request, vendor: str = Query(""), admin: dict = Depends(require_admin)):
    product = {"product_type": "vehicle_unit", "vendor_slug": vendor, "status": "draft", "transport_services": {"airport_transfer": True, "private_drop_off": True}}
    return templates.TemplateResponse("admin/vendor_products/form.html", ctx(request, admin, title="Add Vendor Product", mode="create", product=product, vendors=await load_vendors(), transport_tiers=await load_transport_tiers(), error=None))


@router.post("/admin/products/create", response_class=HTMLResponse)
async def product_create(request: Request, admin: dict = Depends(require_admin), cover_image: UploadFile = File(None), name: str = Form(...), slug: str = Form(""), vendor_slug: str = Form(...), product_type: str = Form("vehicle_unit"), tier_id: str = Form(""), airport_transfer_enabled: str = Form(None), private_drop_off_enabled: str = Form(None), category: str = Form("vehicle_unit"), status: str = Form("draft"), public_visibility: str = Form(None), featured: str = Form(None), short_description: str = Form(None), description: str = Form(None), base_price: str = Form(None), price_type: str = Form("fixed"), currency: str = Form("IDR"), duration: str = Form(None), passengers: str = Form(None), luggage: str = Form(None), brand: str = Form(None), model: str = Form(None), transmission: str = Form(None), year: str = Form(None), included: str = Form(None), excluded: str = Form(None), images: str = Form(None), internal_notes: str = Form(None)):
    form = locals().copy()
    doc, final_slug = await build_doc(None, form, cover_image)
    await get_collection("products").insert_one(doc)
    return RedirectResponse(url=f"/admin/products/{final_slug}?created=1", status_code=303)


@router.get("/admin/products/{slug}", response_class=HTMLResponse)
async def product_detail(request: Request, slug: str, admin: dict = Depends(require_admin)):
    vendors = await load_vendors()
    doc = await get_collection("products").find_one({"slug": slug})
    if not doc:
        raise HTTPException(status_code=404, detail="Product not found")
    product = prepare_product(doc, vendor_map(vendors))
    return templates.TemplateResponse("admin/vendor_products/detail.html", ctx(request, admin, title=product.get("name"), product=product, vendor=vendor_map(vendors).get(product.get("vendor_slug"))))


@router.get("/admin/products/{slug}/edit", response_class=HTMLResponse)
async def product_edit_page(request: Request, slug: str, admin: dict = Depends(require_admin)):
    vendors = await load_vendors()
    doc = await get_collection("products").find_one({"slug": slug})
    if not doc:
        raise HTTPException(status_code=404, detail="Product not found")
    return templates.TemplateResponse("admin/vendor_products/form.html", ctx(request, admin, title=f"Edit {doc.get('name')}", mode="edit", product=prepare_product(doc, vendor_map(vendors)), vendors=vendors, transport_tiers=await load_transport_tiers(), error=None))


@router.post("/admin/products/{slug}/edit", response_class=HTMLResponse)
async def product_update(request: Request, slug: str, admin: dict = Depends(require_admin), cover_image: UploadFile = File(None), name: str = Form(...), new_slug: str = Form("", alias="slug"), vendor_slug: str = Form(...), product_type: str = Form("vehicle_unit"), tier_id: str = Form(""), airport_transfer_enabled: str = Form(None), private_drop_off_enabled: str = Form(None), category: str = Form("vehicle_unit"), status: str = Form("draft"), public_visibility: str = Form(None), featured: str = Form(None), short_description: str = Form(None), description: str = Form(None), base_price: str = Form(None), price_type: str = Form("fixed"), currency: str = Form("IDR"), duration: str = Form(None), passengers: str = Form(None), luggage: str = Form(None), brand: str = Form(None), model: str = Form(None), transmission: str = Form(None), year: str = Form(None), included: str = Form(None), excluded: str = Form(None), images: str = Form(None), internal_notes: str = Form(None)):
    col = get_collection("products")
    existing = await col.find_one({"slug": slug})
    if not existing:
        raise HTTPException(status_code=404, detail="Product not found")
    form = locals().copy()
    form["slug"] = new_slug or slug
    doc, final_slug = await build_doc(existing, form, cover_image)
    await col.update_one({"slug": slug}, {"$set": doc})
    return RedirectResponse(url=f"/admin/products/{final_slug}?updated=1", status_code=303)


@router.post("/admin/products/{slug}/status", response_class=HTMLResponse)
async def product_status(slug: str, status: str = Form(...), admin: dict = Depends(require_admin)):
    status = normal_status(status)
    active = status == "active"
    result = await get_collection("products").update_one({"slug": slug}, {"$set": {"status": status, "is_published": active, "hidden_at": None if active else datetime.now(timezone.utc), "updated_at": datetime.now(timezone.utc)}})
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Product not found")
    return RedirectResponse(url=f"/admin/products/{slug}?status_updated=1", status_code=303)
