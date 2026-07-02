"""
Product Factory router.

Factory pattern endpoints for composing tour packages from
base activities + add-ons + pricing rules.
All data is stored in and served from the MongoDB `products` collection.
"""

from fastapi import APIRouter, Depends, Form, HTTPException, status, UploadFile, File, Request, Query
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from typing import List, Optional
import logging
import re

from app.core.database import get_collection
from app.core.auth import require_user
from app.models.product import ProductModel, PricingRule, TransportDetail, ActivityDetail, TransportSpecifications
from app.core.image_engine import process_product_image

router = APIRouter()
manager_router = APIRouter()
templates = Jinja2Templates(directory="app/templates")
logger = logging.getLogger(__name__)

LABEL_OVERRIDES = {
    "airporttransfer": "Airport Transfer",
    "dropoff": "Drop Off",
    "hikingtrail": "Hiking Trail",
    "jeeptour": "Jeep Tour",
    "seafoodrestaurant": "Seafood Restaurant",
    "touristattraction": "Tourist Attraction",
    "watersport": "Water Sport",
}


# ── Helpers ───────────────────────────────────────────────────────────────────

def _coerce_id(doc: dict) -> dict:
    if "_id" in doc:
        doc["_id"] = str(doc["_id"])
    return doc


def _humanize_label(value: Optional[str]) -> str:
    if not value:
        return "Experience"
    compact = re.sub(r"[^a-z0-9]+", "", str(value).lower())
    if compact in LABEL_OVERRIDES:
        return LABEL_OVERRIDES[compact]
    label = re.sub(r"[_-]+", " ", str(value)).strip()
    label = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", label)
    return label.title()


def _image_url(path: Optional[str]) -> Optional[str]:
    if not path:
        return None
    if path.startswith(("http://", "https://", "/")):
        return path
    return f"/{path}"


def _product_card(product: dict) -> dict:
    pricing = product.get("pricing") or {}
    category_id = product.get("category_id") or "experience"
    return {
        **product,
        "card_type": "product",
        "source": "products",
        "display_name": product.get("name") or "Untitled Experience",
        "display_category": _humanize_label(category_id),
        "display_location": "Bali",
        "display_image": _image_url(
            product.get("cover_url")
            or ((product.get("transport") or {}).get("exterior_photo_url"))
            or ((product.get("tier") or {}).get("cover_url"))
            or ((product.get("category") or {}).get("cover_url"))
        ),
        "display_currency": pricing.get("currency", "IDR"),
        "display_price": pricing.get("min_charge") or pricing.get("base_price"),
        "display_price_caption": "Mulai Dari",
        "display_rating": product.get("rating", 0),
        "display_popular": product.get("is_popular") is True,
        "display_href": f"/products/{product.get('slug')}",
        "admin_edit_href": f"/admin/products/{product.get('slug')}/edit",
        "display_external": False,
        "category_filter": category_id,
    }


def _property_card(prop: dict) -> dict:
    address = prop.get("alamat") or {}
    images = prop.get("images") or []
    location_parts = [
        address.get("kabupaten"),
        address.get("provinsi"),
    ]
    location = ", ".join(part for part in location_parts if part) or "Bali"
    category_id = prop.get("tipe_produk") or "destination"
    return {
        **prop,
        "card_type": "property",
        "source": "properties",
        "display_name": prop.get("nama_tempat") or prop.get("slug") or "Untitled Place",
        "display_category": _humanize_label(category_id),
        "display_location": location,
        "display_image": _image_url(images[0] if images else None),
        "display_currency": None,
        "display_price": None,
        "display_price_caption": "Destinasi",
        "display_rating": None,
        "display_popular": prop.get("is_popular") is True,
        "display_href": prop.get("url_website") or f"#property-{prop.get('slug', '')}",
        "admin_edit_href": f"/admin/properties/{prop.get('slug')}/edit",
        "display_external": bool(prop.get("url_website")),
        "category_filter": category_id,
    }


def _package_card(package: dict) -> dict:
    preview = package.get("pricing_preview") or {}
    category_id = package.get("category_id") or "tour-package"
    return {
        **package,
        "card_type": "package",
        "source": "packages",
        "display_name": package.get("name") or "Untitled Package",
        "display_category": _humanize_label(category_id),
        "display_location": "Bali",
        "display_image": _image_url(package.get("cover_url")),
        "display_currency": preview.get("currency", "IDR"),
        "display_price": preview.get("estimated_total_for_2_adult") or preview.get("estimated_total_2_adults") or preview.get("unit_total"),
        "display_price_caption": "Paket Mulai",
        "display_rating": None,
        "display_popular": package.get("is_popular") is True,
        "display_href": f"#package-{package.get('slug', '')}",
        "admin_edit_href": f"/admin/packages/{package.get('slug')}/builder",
        "display_external": False,
        "category_filter": category_id,
    }


def get_pagination_items(current_page: int, total_pages: int) -> list[int | str]:
    if total_pages <= 7:
        return list(range(1, total_pages + 1))

    if current_page <= 4:
        return [1, 2, 3, 4, "...", total_pages]

    if current_page >= total_pages - 3:
        return [1, "...", total_pages - 3, total_pages - 2, total_pages - 1, total_pages]

    return [
        1,
        "...",
        current_page - 2,
        current_page - 1,
        current_page,
        current_page + 1,
        current_page + 2,
        "...",
        total_pages,
    ]


def _is_admin_user(user: dict) -> bool:
    return user.get("role") in {"admin", "super_admin"}


def _user_vendor_slug(user: dict) -> str | None:
    slug = user.get("slug")
    return str(slug).strip() if slug else None


def _require_product_manager(
    user: dict,
    *,
    product: dict | None = None,
    vendor_slug: str | None = None,
) -> None:
    """Allow admins or the vendor that owns the product/vendor_slug."""
    if _is_admin_user(user):
        return

    if user.get("role") != "vendor":
        raise HTTPException(status_code=403, detail="Only admins or vendors can manage products.")

    expected_slug = str(vendor_slug or (product or {}).get("vendor_slug") or "").strip()
    current_slug = _user_vendor_slug(user)
    if not current_slug or not expected_slug or current_slug != expected_slug:
        raise HTTPException(status_code=403, detail="You can only manage your own products.")


# ── Routes ────────────────────────────────────────────────────────────────────

@router.get("/", response_class=HTMLResponse, summary="List published products")
async def list_products(
    request: Request,
    category_id: Optional[str] = Query(None),
    published_only: bool = True,
    page: int = Query(1, ge=1),
):
    """Return marketplace cards from products and properties."""
    col = get_collection("products")
    query = {"is_published": {"$ne": False}} if published_only else {}
    
    if category_id and category_id != "all":
        query["category_id"] = category_id

    docs = await col.find(query).to_list(length=200)
    products = [_coerce_id(d) for d in docs]
    
    # Fetch categories and tiers for cover fallback
    cats_col = get_collection("master_categories")
    cats = await cats_col.find({}).to_list(length=100)
    # Coerce IDs for categories too
    cats = [_coerce_id(c) for c in cats]
    for c in cats:
        c["display_label"] = _humanize_label(c.get("id") or c.get("id_slug") or c.get("label"))
    cat_map = {c.get("id") or c.get("id_slug"): c for c in cats}
    
    tiers_col = get_collection("master_tiers")
    tiers_docs = await tiers_col.find({}).to_list(length=100)
    tier_map = {t.get("id") or t.get("id_slug"): t for t in tiers_docs}
    
    for p in products:
        cat_id = p.get("category_id")
        if cat_id in cat_map:
            p["category"] = cat_map[cat_id]
        
        # Attach tier if it's a transport product
        if p.get("transport") and p["transport"].get("tier"):
            tier_id = p["transport"]["tier"]
            if tier_id in tier_map:
                p["tier"] = tier_map[tier_id]
    properties_col = get_collection("properties")
    properties_query = {"is_published": {"$ne": False}} if published_only else {}
    if category_id and category_id != "all":
        properties_query["tipe_produk"] = category_id
    property_docs = await properties_col.find(properties_query).to_list(length=200)
    properties = [_coerce_id(d) for d in property_docs]
    property_types = await properties_col.distinct("tipe_produk")
    packages_col = get_collection("packages")
    packages_query = {"is_published": {"$ne": False}, "is_route_valid": True} if published_only else {}
    if category_id and category_id != "all":
        packages_query["category_id"] = category_id
    package_docs = await packages_col.find(packages_query).to_list(length=200)
    packages = [_coerce_id(d) for d in package_docs]

    property_categories = {}
    for prop_type in property_types:
        if prop_type:
            property_categories[prop_type] = {
                "id": prop_type,
                "id_slug": prop_type,
                "label": _humanize_label(prop_type),
                "display_label": _humanize_label(prop_type),
            }

    merged_categories = cats + [
        cat for key, cat in sorted(property_categories.items())
        if key not in cat_map
    ]
    if not any((cat.get("id") or cat.get("id_slug")) == "tour-package" for cat in merged_categories):
        merged_categories.append({
            "id": "tour-package",
            "id_slug": "tour-package",
            "label": "Tour Package",
            "display_label": "Tour Package",
        })

    marketplace_items = [_product_card(p) for p in products] + [_property_card(p) for p in properties] + [_package_card(p) for p in packages]
    per_page = 10
    total_items = len(marketplace_items)
    total_pages = max(1, (total_items + per_page - 1) // per_page)
    current_page = min(page, total_pages)
    start = (current_page - 1) * per_page
    paginated_items = marketplace_items[start:start + per_page]

    logger.info(
        "Products marketplace page rendered: category=%s page=%s per_page=%s total_items=%s shown_items=%s products=%s properties=%s packages=%s",
        category_id or "all",
        current_page,
        per_page,
        total_items,
        len(paginated_items),
        len(products),
        len(properties),
        len(packages),
    )

    return templates.TemplateResponse("products/list.html", {
        "request": request,
        "products": paginated_items,
        "categories": merged_categories,
        "active_category": category_id or "all",
        "pagination": {
            "page": current_page,
            "per_page": per_page,
            "total_items": total_items,
            "total_pages": total_pages,
            "has_prev": current_page > 1,
            "has_next": current_page < total_pages,
            "prev_page": current_page - 1,
            "next_page": current_page + 1,
            "page_items": get_pagination_items(current_page, total_pages),
        },
        "title": "Explore Experiences — Bro Dewata"
    })


@manager_router.post("/", status_code=status.HTTP_201_CREATED, summary="Create a tour package")
async def create_product(
    name:        Optional[str] = Form(None),
    slug:        Optional[str] = Form(None),
    vendor_slug: str           = Form(...),
    category_id: str           = Form(...),
    description: Optional[str] = Form(None),
    is_published: str          = Form("false"),
    service_types: List[str]   = Form([]),
    amenities:   List[str]     = Form([]),
    # Transport fields
    unit_type:   str           = Form(...),
    tier:        str           = Form(...),
    brand:       str           = Form(...),
    model_name:  str           = Form(...),
    plate_number:str           = Form(...),
    passenger_capacity: str    = Form("0"),
    luggage_capacity: str      = Form("0"),
    cover_photo: Optional[UploadFile] = File(None),
    exterior_photo: Optional[UploadFile] = File(None),
    interior_photo: Optional[UploadFile] = File(None),
    user: dict = Depends(require_user),
):
    _require_product_manager(user, vendor_slug=vendor_slug)

    def slugify(text: str) -> str:
        text = text.lower().strip()
        text = re.sub(r"[^a-z0-9]+", "-", text)
        text = re.sub(r"-+", "-", text)
        return text.strip("-")

    # Dynamic auto-slug generation if empty
    if not slug or not slug.strip():
        slug = slugify(f"{brand} {model_name} {plate_number}")
    else:
        slug = slugify(slug)

    # Validations
    if not name or not name.strip():
        raise HTTPException(status_code=400, detail="Product Name is required.")
    if not vendor_slug or not vendor_slug.strip():
        raise HTTPException(status_code=400, detail="Vendor is required.")
    if not category_id or not category_id.strip():
        raise HTTPException(status_code=400, detail="Category is required.")
    if not service_types:
        raise HTTPException(status_code=400, detail="Please select at least one transport service category.")
    if not unit_type or not unit_type.strip():
        raise HTTPException(status_code=400, detail="Unit Type is required.")
    if not tier or not tier.strip():
        raise HTTPException(status_code=400, detail="Service Tier is required.")
    if not brand or not brand.strip():
        raise HTTPException(status_code=400, detail="Brand is required.")
    if not model_name or not model_name.strip():
        raise HTTPException(status_code=400, detail="Model is required.")
    if not plate_number or not plate_number.strip():
        raise HTTPException(status_code=400, detail="Plate Number is required.")

    try:
        pass_cap = int(passenger_capacity)
        if pass_cap < 0:
            raise ValueError()
    except ValueError:
        raise HTTPException(status_code=400, detail="Passenger capacity must be a non-negative number.")

    try:
        lug_cap = int(luggage_capacity)
        if lug_cap < 0:
            raise ValueError()
    except ValueError:
        raise HTTPException(status_code=400, detail="Luggage capacity must be a non-negative number.")

    col = get_collection("products")

    # Duplicate slug guard
    if await col.find_one({"slug": slug}):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Slug already exists. Please use another slug.",
        )

    ext_url = ""
    int_url = ""
    
    if exterior_photo and exterior_photo.filename:
        ext_url = await process_product_image(exterior_photo, unit_type, brand, model_name, plate_number)
    
    if interior_photo and interior_photo.filename:
        int_url = await process_product_image(interior_photo, unit_type, brand, model_name, plate_number)

    cover_url = ""
    if cover_photo and cover_photo.filename:
        cover_url = await process_product_image(cover_photo, unit_type, brand, model_name, plate_number)

    # Fallback to exterior photo if cover image is empty
    if not cover_url and ext_url:
        cover_url = ext_url

    # Fallback to default tier cover if both are empty
    if not cover_url and tier:
        tiers_col = get_collection("master_tiers")
        tier_doc = await tiers_col.find_one({"id": tier.lower()})
        if not tier_doc:
            tier_doc = await tiers_col.find_one({"id_slug": tier.lower()})
        if tier_doc:
            cover_url = tier_doc.get("cover_url")

    transport = TransportDetail(
        unit_type=unit_type,
        tier=tier,
        brand=brand,
        model=model_name,
        plate_number=plate_number,
        exterior_photo_url=ext_url,
        interior_photo_url=int_url,
        specifications=TransportSpecifications(
            passenger_capacity=pass_cap,
            luggage_capacity=lug_cap
        )
    )

    is_published_bool = is_published.lower() == "true"

    product = ProductModel(
        name=name,
        slug=slug,
        vendor_slug=vendor_slug,
        category_id=category_id,
        service_types=service_types,
        description=description,
        cover_url=cover_url,
        amenities=amenities,
        transport=transport,
        activity=None,
        add_ons=[],
        pricing=None,
        is_published=is_published_bool,
        rating=0.0
    )

    result = await col.insert_one(
        product.model_dump(by_alias=True, exclude={"id"})
    )
    from fastapi.responses import RedirectResponse
    return RedirectResponse(
        url=f"/admin/vendor/experiences/{slug}/edit?success=Product+created+successfully.",
        status_code=303
    )


@router.get("/{slug}", response_class=HTMLResponse, summary="Get product details")
async def get_product(request: Request, slug: str):
    col = get_collection("products")
    doc = await col.find_one({"slug": slug})
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND,
                            detail="Product not found.")
    
    product = _coerce_id(doc)
    
    # Fetch category and tier for cover fallback
    cats_col = get_collection("master_categories")
    cat_doc = await cats_col.find_one({"id": product.get("category_id")})
    if not cat_doc:
        cat_doc = await cats_col.find_one({"id_slug": product.get("category_id")})
    product["category"] = cat_doc

    if product.get("transport") and product["transport"].get("tier"):
        tiers_col = get_collection("master_tiers")
        tier_id = product["transport"]["tier"]
        tier_doc = await tiers_col.find_one({"id": tier_id})
        if not tier_doc:
            tier_doc = await tiers_col.find_one({"id_slug": tier_id})
        product["tier"] = tier_doc
    return templates.TemplateResponse("products/detail.html", {
        "request": request,
        "product": product
    })


@manager_router.patch("/{slug}/publish", summary="Toggle product published state")
async def toggle_publish(slug: str, publish: str = "true", user: dict = Depends(require_user)):
    col = get_collection("products")
    product = await col.find_one({"slug": slug})
    if not product:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND,
                            detail="Product not found.")
    _require_product_manager(user, product=product)
    
    # Explicitly convert string to bool since HTMX sends as string
    is_live = publish.lower() == "true"
    
    result = await col.update_one({"slug": slug}, {"$set": {"is_published": is_live}})
    if result.matched_count == 0:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND,
                            detail="Product not found.")
    
    # Return the updated button fragment
    if is_live:
        return HTMLResponse(content=f"""
            <div id="publish-status-{slug}">
                <button class="chip-active !h-6 !px-2 !text-[9px] !rounded-lg hover:opacity-80 transition-opacity"
                        hx-patch="/admin/products/{slug}/publish?publish=false"
                        hx-target="#publish-status-{slug}"
                        hx-swap="outerHTML">
                    LIVE
                </button>
            </div>
        """)
    else:
        return HTMLResponse(content=f"""
            <div id="publish-status-{slug}">
                <button class="chip !h-6 !px-2 !text-[9px] !rounded-lg hover:bg-primary/20 hover:text-primary transition-all"
                        hx-patch="/admin/products/{slug}/publish?publish=true"
                        hx-target="#publish-status-{slug}"
                        hx-swap="outerHTML">
                    DRAFT
                </button>
            </div>
        """)


@manager_router.post("/{slug}/update", summary="Update an existing experience")
async def update_product(
    slug:         str,
    name:         Optional[str] = Form(None),
    description:  str           = Form(...),
    category_id:  str           = Form(...),
    base_price:   Optional[float] = Form(None),
    currency:     str           = Form("IDR"),
    discount_pct: float         = Form(0.0),
    price_per_km: Optional[float] = Form(None),
    min_charge:   Optional[float] = Form(None),
    amenities:    List[str]     = Form([]),
    price_6h:     Optional[float] = Form(None),
    price_10h:    Optional[float] = Form(None),
    price_12h:    Optional[float] = Form(None),
    # Transport fields
    unit_type:    Optional[str] = Form(None),
    tier:         Optional[str] = Form(None),
    plate_number: Optional[str] = Form(None),
    brand:        Optional[str] = Form(None),
    model_name:   Optional[str] = Form(None),
    passenger_capacity: str     = Form("0"),
    luggage_capacity: str       = Form("0"),
    service_types: List[str]    = Form([]),
    is_published: str           = Form("false"),
    cover_photo:  Optional[UploadFile] = File(None),
    exterior_photo: Optional[UploadFile] = File(None),
    interior_photo: Optional[UploadFile] = File(None),
    # Vendor context
    vendor_slug:  str           = Form(...),
    user: dict = Depends(require_user),
):
    products_col = get_collection("products")
    existing = await products_col.find_one({"slug": slug})
    if not existing:
        raise HTTPException(status_code=404, detail="Product not found")
    _require_product_manager(user, product=existing)

    if not _is_admin_user(user) and str(vendor_slug).strip() != str(existing.get("vendor_slug") or "").strip():
        raise HTTPException(status_code=403, detail="You can only update your own vendor products.")

    if not service_types:
        raise HTTPException(status_code=400, detail="Please select at least one transport service category.")

    is_published_bool = is_published.lower() == "true"

    try:
        pass_cap = int(passenger_capacity)
        if pass_cap < 0:
            pass_cap = 0
    except ValueError:
        pass_cap = 0

    try:
        lug_cap = int(luggage_capacity)
        if lug_cap < 0:
            lug_cap = 0
    except ValueError:
        lug_cap = 0

    update_data = {
        "description": description,
        "category_id": category_id,
        "amenities": amenities,
        "service_types": service_types,
        "is_published": is_published_bool,
    }

    if name:
        update_data["name"] = name

    # Handle Transport updates if applicable
    if unit_type:
        transport_data = existing.get("transport", {})
        if not transport_data: transport_data = {}
        
        transport_data.update({
            "unit_type": unit_type,
            "tier": tier,
            "plate_number": plate_number,
            "brand": brand,
            "model": model_name,
            "specifications": {
                "passenger_capacity": pass_cap,
                "luggage_capacity": lug_cap
            }
        })
        
        if exterior_photo and exterior_photo.filename:
            path = await process_product_image(exterior_photo, unit_type, brand, model_name, plate_number)
            transport_data["exterior_photo_url"] = path
        if interior_photo and interior_photo.filename:
            path = await process_product_image(interior_photo, unit_type, brand, model_name, plate_number)
            transport_data["interior_photo_url"] = path

        if cover_photo and cover_photo.filename:
            path = await process_product_image(cover_photo, unit_type, brand, model_name, plate_number)
            update_data["cover_url"] = path
        elif not existing.get("cover_url") and transport_data.get("exterior_photo_url"):
            update_data["cover_url"] = transport_data["exterior_photo_url"]
            
        # Always try to get/refresh from tier fallback for transport products
        if tier:
            tiers_col = get_collection("master_tiers")
            tier_doc = await tiers_col.find_one({"id": tier.lower()})
            if not tier_doc:
                tier_doc = await tiers_col.find_one({"id_slug": tier.lower()})
            if tier_doc and tier_doc.get("cover_url") and not cover_photo:
                if not update_data.get("cover_url") and not existing.get("cover_url"):
                    update_data["cover_url"] = tier_doc["cover_url"]

        update_data["transport"] = transport_data

    await products_col.update_one({"slug": slug}, {"$set": update_data})
    
    from fastapi.responses import RedirectResponse
    return RedirectResponse(url=f"/admin/vendor/experiences/{slug}/edit?success=Product+updated+successfully.", status_code=303)


@manager_router.delete("/{slug}", summary="Delete an experience")
async def delete_product(slug: str, user: dict = Depends(require_user)):
    products_col = get_collection("products")
    existing = await products_col.find_one({"slug": slug})
    if not existing:
        raise HTTPException(status_code=404, detail="Product not found")
    _require_product_manager(user, product=existing)

    res = await products_col.delete_one({"slug": slug})
    if res.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Product not found")
    return HTMLResponse(content="")

