"""
Product Factory router.

Factory pattern endpoints for composing tour packages from
base activities + add-ons + pricing rules.
All data is stored in and served from the MongoDB `products` collection.
"""

from fastapi import APIRouter, Form, HTTPException, status, UploadFile, File, Request, Query
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from typing import List, Optional
import logging
import re

from app.core.database import get_collection
from app.models.product import ProductModel, PricingRule, TransportDetail, ActivityDetail
from app.core.image_engine import process_product_image

router = APIRouter()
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


@router.post("/", status_code=status.HTTP_201_CREATED, summary="Create a tour package")
async def create_product(
    name:        Optional[str] = Form(None),
    slug:        str           = Form(...),
    vendor_slug: str           = Form(...),
    category_id: str           = Form(...),
    description: Optional[str] = Form(None),
    add_ons:     Optional[str] = Form(None),   # comma-separated
    base_price:  Optional[float] = Form(None),
    currency:    str           = Form("IDR"),
    discount_pct: float        = Form(0.0),
    price_per_km: Optional[float] = Form(None),
    min_charge:  Optional[float] = Form(None),
    amenities:   Optional[str] = Form(None),   # comma-separated
    price_6h:    Optional[float] = Form(None),
    price_10h:   Optional[float] = Form(None),
    price_12h:   Optional[float] = Form(None),
    # Transport fields
    unit_type:   Optional[str] = Form(None),
    tier:        str           = Form("STANDARD"),
    brand:       Optional[str] = Form(None),
    model_name:  Optional[str] = Form(None),
    plate_number:Optional[str] = Form(None),
    exterior_photo: Optional[UploadFile] = File(None),
    interior_photo: Optional[UploadFile] = File(None),
    # Activity fields
    lat:         Optional[float] = Form(None),
    lng:         Optional[float] = Form(None),
    time_slots:  Optional[str] = Form(None),   # comma-separated
):
    slug = slug.lower().strip()
    col = get_collection("products")

    # Duplicate slug guard
    if await col.find_one({"slug": slug}):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"A product with slug '{slug}' already exists.",
        )

    pricing = None
    if base_price is not None:
        pricing = PricingRule(
            currency=currency,
            base_price=base_price,
            discount_pct=discount_pct,
            price_per_km=price_per_km,
            min_charge=min_charge,
            price_6h=price_6h,
            price_10h=price_10h,
            price_12h=price_12h,
        )

    # Fetch vendor to check type if name is missing
    vendors_col = get_collection("vendors")
    vendor = await vendors_col.find_one({"slug": vendor_slug})
    
    # Auto-generate name for Transport vendors if not provided
    if not name and vendor and vendor.get("vendor_type") == "TRANSPORT":
        name = f"{brand} {model_name}" if brand and model_name else "Transport Unit"

    if not name:
        raise HTTPException(status_code=400, detail="Product name is required.")

    transport = None
    cover_url = None
    if unit_type and brand and model_name and plate_number:
        ext_url = ""
        int_url = ""
        
        if exterior_photo and exterior_photo.filename:
            ext_url = await process_product_image(exterior_photo, unit_type, brand, model_name, plate_number)
            # We don't automatically set cover_url = ext_url here anymore
            # because the user wants the tier cover regardless.
        
        if interior_photo and interior_photo.filename:
            int_url = await process_product_image(interior_photo, unit_type, brand, model_name, plate_number)

        # Always try to get from tier for transport products
        if tier:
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
            interior_photo_url=int_url
        )

    activity = None
    if lat is not None and lng is not None:
        activity = ActivityDetail(
            coordinates=[lng, lat],
            time_slots=[s.strip() for s in time_slots.split(",")] if time_slots else [],
            pickup_extra_charge=0.0
        )

    product = ProductModel(
        name=name,
        slug=slug,
        vendor_slug=vendor_slug,
        category_id=category_id,
        description=description,
        cover_url=cover_url,
        amenities=[a.strip() for a in amenities.split(",")] if amenities else [],
        transport=transport,
        activity=activity,
        add_ons=[a.strip() for a in add_ons.split(",")] if add_ons else [],
        pricing=pricing,
    )

    result = await col.insert_one(
        product.model_dump(by_alias=True, exclude={"id"})
    )
    from fastapi.responses import RedirectResponse
    return RedirectResponse(url=f"/admin/vendors/{vendor_slug}", status_code=303)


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


@router.patch("/{slug}/publish", summary="Toggle product published state")
async def toggle_publish(slug: str, publish: str = "true"):
    col = get_collection("products")
    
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
                        hx-patch="/products/{slug}/publish?publish=false"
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
                        hx-patch="/products/{slug}/publish?publish=true"
                        hx-target="#publish-status-{slug}"
                        hx-swap="outerHTML">
                    DRAFT
                </button>
            </div>
        """)


@router.post("/{slug}/update", summary="Update an existing experience")
async def update_product(
    slug:         str,
    name:         Optional[str] = Form(None),
    description:  str           = Form(...),
    category_id:  str           = Form(...),
    base_price:   float         = Form(...),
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
    exterior_photo: Optional[UploadFile] = File(None),
    interior_photo: Optional[UploadFile] = File(None),
    # Vendor context
    vendor_slug:  str           = Form(...)
):
    products_col = get_collection("products")
    existing = await products_col.find_one({"slug": slug})
    if not existing:
        raise HTTPException(status_code=404, detail="Product not found")

    # Update pricing
    pricing = PricingRule(
        currency=currency,
        base_price=base_price,
        discount_pct=discount_pct,
        price_per_km=price_per_km,
        min_charge=min_charge,
        price_6h=price_6h,
        price_10h=price_10h,
        price_12h=price_12h
    )

    update_data = {
        "description": description,
        "category_id": category_id,
        "pricing": pricing.model_dump(),
        "amenities": amenities,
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
            "model": model_name
        })
        
        if exterior_photo and exterior_photo.filename:
            path = await process_product_image(exterior_photo, unit_type, brand, model_name, plate_number)
            transport_data["exterior_photo_url"] = path
            # Note: We are NOT setting update_data["cover_url"] here 
            # because the user wants to prioritize the tier cover.
        if interior_photo and interior_photo.filename:
            path = await process_product_image(interior_photo, unit_type, brand, model_name, plate_number)
            transport_data["interior_photo_url"] = path
            
        # Always try to get/refresh from tier fallback for transport products
        if tier:
            tiers_col = get_collection("master_tiers")
            tier_doc = await tiers_col.find_one({"id": tier.lower()})
            if not tier_doc:
                tier_doc = await tiers_col.find_one({"id_slug": tier.lower()})
            if tier_doc and tier_doc.get("cover_url"):
                update_data["cover_url"] = tier_doc["cover_url"]

        update_data["transport"] = transport_data

    await products_col.update_one({"slug": slug}, {"$set": update_data})
    
    from fastapi.responses import RedirectResponse
    return RedirectResponse(url=f"/admin/vendors/{vendor_slug}", status_code=303)


@router.delete("/{slug}", summary="Delete an experience")
async def delete_product(slug: str):
    products_col = get_collection("products")
    res = await products_col.delete_one({"slug": slug})
    if res.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Product not found")
    return HTMLResponse(content="")

