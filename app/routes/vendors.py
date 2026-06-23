"""
Vendors router.

CRUD endpoints for partner/vendor management.
Includes invitation flow and optional logo upload via image_engine.
"""

from datetime import datetime, timedelta, timezone
import re

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    UploadFile,
    status,
)
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app.core.auth import require_admin
from app.core.database import get_collection
from app.core.security import create_access_token
from app.models.vendor import VendorModel, VendorType
from app.services.email import email_service
from app.services.image_engine import image_engine

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")

_VENDOR_TYPES = ["vendor", "partner", "both"]
_VENDOR_CATEGORIES = [
    "transport",
    "tour_guide",
    "hotel",
    "villa",
    "restaurant",
    "activity",
    "boat",
    "photographer",
    "ticket_supplier",
    "travel_agent",
    "other",
]
_VENDOR_STATUSES = ["active", "inactive", "pending", "blacklisted"]


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", (value or "").lower()).strip("-")
    return slug or "vendor"


def _clean_optional(value: str | None) -> str | None:
    if value is None:
        return None
    value = str(value).strip()
    return value or None


def _bool_from_form(value: str | bool | None) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    return str(value).lower() in {"1", "true", "yes", "on"}


def _normalise_status(status_value: str | None, is_active: bool | None = None) -> str:
    value = (status_value or "").strip().lower()
    if value in _VENDOR_STATUSES:
        return value
    if is_active is True:
        return "active"
    if is_active is False:
        return "pending"
    return "pending"


def _normalise_type(value: str | None) -> str:
    value = (value or "vendor").strip().lower()
    return value if value in _VENDOR_TYPES else "vendor"


def _normalise_category(value: str | None) -> str:
    value = (value or "other").strip().lower()
    return value if value in _VENDOR_CATEGORIES else "other"


def _image_src(path: str | None) -> str | None:
    if not path:
        return None
    if path.startswith(("http://", "https://", "/")):
        return path
    return f"/{path}"


def _prepare_vendor(vendor: dict) -> dict:
    vendor["_id"] = str(vendor.get("_id"))
    vendor["type"] = _normalise_type(vendor.get("type") or vendor.get("partner_type"))
    vendor["category"] = _normalise_category(vendor.get("category") or vendor.get("vendor_category") or vendor.get("vendor_type"))
    vendor["status"] = _normalise_status(vendor.get("status"), vendor.get("is_active"))
    vendor["is_active"] = vendor["status"] == "active" or bool(vendor.get("is_active"))
    vendor["public_visibility"] = bool(vendor.get("public_visibility"))
    vendor["logo_src"] = _image_src(vendor.get("logo_url"))
    vendor["display_phone"] = vendor.get("whatsapp") or vendor.get("phone") or "-"
    return vendor


def _vendor_context(request: Request, admin: dict | None = None, **extra) -> dict:
    return {
        "request": request,
        "admin": admin or getattr(request.state, "admin", {"name": "Admin"}),
        "vendor_types": _VENDOR_TYPES,
        "vendor_categories": _VENDOR_CATEGORIES,
        "vendor_statuses": _VENDOR_STATUSES,
        **extra,
    }


async def _next_available_slug(collection, base_slug: str, current_slug: str | None = None) -> str:
    slug = _slugify(base_slug)
    candidate = slug
    counter = 2
    while True:
        existing = await collection.find_one({"slug": candidate})
        if not existing or (current_slug and existing.get("slug") == current_slug):
            return candidate
        candidate = f"{slug}-{counter}"
        counter += 1


@router.get("/", response_class=HTMLResponse, summary="Admin: List partners/vendors UI")
async def list_vendors_ui(
    request: Request,
    q: str = Query(""),
    status_filter: str = Query("all", alias="status"),
    type_filter: str = Query("all", alias="type"),
    category_filter: str = Query("all", alias="category"),
    visibility_filter: str = Query("all", alias="visibility"),
    admin: dict = Depends(require_admin),
):
    """Render the partners & vendors management UI with search and filters."""
    collection = get_collection("vendors")

    query: dict = {}

    if status_filter != "all":
        if status_filter == "active":
            query["$or"] = [{"status": "active"}, {"is_active": True}]
        elif status_filter == "pending":
            query["$or"] = [{"status": "pending"}, {"is_active": False}]
        else:
            query["status"] = status_filter

    if type_filter != "all":
        query["type"] = type_filter

    if category_filter != "all":
        query["$or"] = [
            *query.get("$or", []),
            {"category": category_filter},
            {"vendor_category": category_filter},
            {"vendor_type": category_filter.upper()},
        ] if "$or" in query else [
            {"category": category_filter},
            {"vendor_category": category_filter},
            {"vendor_type": category_filter.upper()},
        ]

    if visibility_filter == "public":
        query["public_visibility"] = True
    elif visibility_filter == "internal":
        query["$or"] = [
            *query.get("$or", []),
            {"public_visibility": False},
            {"public_visibility": {"$exists": False}},
        ] if "$or" in query else [
            {"public_visibility": False},
            {"public_visibility": {"$exists": False}},
        ]

    if q.strip():
        regex = {"$regex": re.escape(q.strip()), "$options": "i"}
        query["$and"] = query.get("$and", []) + [{
            "$or": [
                {"name": regex},
                {"slug": regex},
                {"email": regex},
                {"phone": regex},
                {"whatsapp": regex},
                {"contact_person": regex},
            ]
        }]

    vendors = await collection.find(query).sort("updated_at", -1).to_list(length=300)
    product_counts = {}
    products_col = get_collection("products")
    for item in await products_col.aggregate([
        {"$group": {"_id": "$vendor_slug", "count": {"$sum": 1}}}
    ]).to_list(length=500):
        if item.get("_id"):
            product_counts[str(item["_id"])] = item["count"]

    prepared_vendors = []
    for vendor in vendors:
        prepared = _prepare_vendor(vendor)
        prepared["product_count"] = product_counts.get(prepared.get("slug"), 0)
        prepared_vendors.append(prepared)

    stats = {
        "total": await collection.count_documents({}),
        "active": await collection.count_documents({"$or": [{"status": "active"}, {"is_active": True}]}),
        "pending": await collection.count_documents({"$or": [{"status": "pending"}, {"is_active": False}]}),
        "public": await collection.count_documents({"public_visibility": True}),
    }

    context = _vendor_context(
        request,
        admin,
        title="Partners & Vendors — Bro Dewata Admin",
        vendors=prepared_vendors,
        current_q=q,
        current_status=status_filter,
        current_type=type_filter,
        current_category=category_filter,
        current_visibility=visibility_filter,
        stats=stats,
    )

    if request.headers.get("HX-Request"):
        return templates.TemplateResponse("admin/partials/vendor_list.html", context)

    return templates.TemplateResponse("admin/vendors.html", context)


@router.get("/add", response_class=HTMLResponse)
async def add_vendor_form(request: Request, admin: dict = Depends(require_admin)):
    """Return the add vendor modal form via HTMX."""
    return templates.TemplateResponse(
        "admin/partials/vendor_form_modal.html",
        _vendor_context(request, admin),
    )


@router.get("/create", response_class=HTMLResponse, summary="Admin: Create partner/vendor form")
async def create_vendor_page(request: Request, admin: dict = Depends(require_admin)):
    return templates.TemplateResponse(
        "admin/vendor_form.html",
        _vendor_context(
            request,
            admin,
            title="Add Partner / Vendor — Bro Dewata Admin",
            mode="create",
            vendor={},
            error=None,
        ),
    )


@router.post("/create", response_class=HTMLResponse, summary="Admin: Create partner/vendor")
async def create_vendor_from_admin(
    request: Request,
    name: str = Form(...),
    slug: str = Form(""),
    type: str = Form("vendor"),
    category: str = Form("other"),
    status_value: str = Form("pending", alias="status"),
    public_visibility: str | None = Form(None),
    contact_person: str | None = Form(None),
    email: str | None = Form(None),
    phone: str | None = Form(None),
    whatsapp: str | None = Form(None),
    website: str | None = Form(None),
    instagram: str | None = Form(None),
    address: str | None = Form(None),
    description: str | None = Form(None),
    internal_notes: str | None = Form(None),
    logo: UploadFile = File(None),
    admin: dict = Depends(require_admin),
):
    collection = get_collection("vendors")
    final_slug = await _next_available_slug(collection, slug or name)

    email_clean = _clean_optional(email)
    if email_clean:
        duplicate_email = await collection.find_one({"email": email_clean.lower()})
        if duplicate_email:
            context = _vendor_context(
                request,
                admin,
                title="Add Partner / Vendor — Bro Dewata Admin",
                mode="create",
                vendor={"name": name, "email": email_clean},
                error="Email already exists on another vendor.",
            )
            return templates.TemplateResponse("admin/vendor_form.html", context, status_code=400)

    logo_url: str | None = None
    if logo and logo.filename:
        logo_url = await image_engine.process(file=logo, slug=f"{final_slug}-logo")

    now = datetime.now(timezone.utc)
    normalised_status = _normalise_status(status_value)
    vendor_doc = {
        "name": name.strip(),
        "slug": final_slug,
        "type": _normalise_type(type),
        "category": _normalise_category(category),
        "vendor_type": "TRANSPORT" if _normalise_category(category) == "transport" else "ACTIVITY",
        "status": normalised_status,
        "is_active": normalised_status == "active",
        "public_visibility": _bool_from_form(public_visibility),
        "contact_person": _clean_optional(contact_person),
        "email": email_clean.lower() if email_clean else None,
        "phone": _clean_optional(phone),
        "whatsapp": _clean_optional(whatsapp),
        "website": _clean_optional(website),
        "instagram": _clean_optional(instagram),
        "address": _clean_optional(address),
        "description": _clean_optional(description),
        "internal_notes": _clean_optional(internal_notes),
        "logo_url": logo_url,
        "rating": 0.0,
        "created_at": now,
        "updated_at": now,
    }
    await collection.insert_one(vendor_doc)
    return RedirectResponse(url=f"/admin/vendors/{final_slug}?created=1", status_code=303)


@router.post("/register", response_class=HTMLResponse)
async def register_vendor(
    request: Request,
    background_tasks: BackgroundTasks,
    name: str = Form(...),
    email: str = Form(...),
    vendor_type: VendorType = Form(...),
    admin: dict = Depends(require_admin),
):
    """Handle invitation-based vendor registration and send invitation."""
    collection = get_collection("vendors")

    slug = await _next_available_slug(collection, name)
    email_clean = email.lower().strip()

    if await collection.find_one({"email": email_clean}):
        raise HTTPException(status_code=409, detail="Vendor email already exists.")

    expires = timedelta(hours=48)
    token = create_access_token({"sub": email_clean, "type": "invitation"}, expires_delta=expires)
    expires_at = datetime.now(timezone.utc) + expires

    vendor = VendorModel(
        name=name,
        slug=slug,
        email=email_clean,
        vendor_type=vendor_type,
        is_active=False,
        invitation_token=token,
        invitation_expires_at=expires_at,
    )

    doc = vendor.model_dump(by_alias=True, exclude={"id"})
    doc.update({
        "type": "vendor",
        "category": "transport" if vendor_type == VendorType.TRANSPORT else "activity",
        "status": "pending",
        "public_visibility": False,
        "created_at": datetime.now(timezone.utc),
        "updated_at": datetime.now(timezone.utc),
    })
    await collection.insert_one(doc)

    background_tasks.add_task(email_service.send_invitation, name, email_clean, token)
    return HTMLResponse(status_code=204, headers={"HX-Trigger": "vendorAdded"})


@router.patch("/{slug}/email", response_class=HTMLResponse)
async def update_vendor_email(request: Request, slug: str, email: str = Form(...), admin: dict = Depends(require_admin)):
    """Inline update vendor email."""
    collection = get_collection("vendors")
    email_clean = email.lower().strip()
    await collection.update_one({"slug": slug}, {"$set": {"email": email_clean, "updated_at": datetime.now(timezone.utc)}})
    return HTMLResponse(content=email_clean)


@router.post("/{slug}/resend", response_class=HTMLResponse)
async def resend_invitation(request: Request, background_tasks: BackgroundTasks, slug: str, admin: dict = Depends(require_admin)):
    """Regenerate invitation token and update expiry."""
    collection = get_collection("vendors")
    vendor = await collection.find_one({"slug": slug})
    if not vendor:
        raise HTTPException(404)
    if not vendor.get("email"):
        raise HTTPException(400, detail="Vendor has no email address.")

    expires = timedelta(hours=48)
    token = create_access_token({"sub": vendor["email"], "type": "invitation"}, expires_delta=expires)
    expires_at = datetime.now(timezone.utc) + expires

    await collection.update_one(
        {"slug": slug},
        {"$set": {"invitation_token": token, "invitation_expires_at": expires_at, "updated_at": datetime.now(timezone.utc)}},
    )

    background_tasks.add_task(email_service.send_invitation, vendor["name"], vendor["email"], token)
    return HTMLResponse(content="Invitation Resent", headers={"HX-Trigger": "notificationSent"})


@router.get("/{slug}/edit-email-form", response_class=HTMLResponse)
async def edit_email_form(request: Request, slug: str, admin: dict = Depends(require_admin)):
    """Return the inline email edit form."""
    collection = get_collection("vendors")
    vendor = await collection.find_one({"slug": slug})
    if not vendor:
        raise HTTPException(404)
    return templates.TemplateResponse(
        "admin/partials/email_edit_form.html",
        {"request": request, "slug": slug, "email": vendor.get("email") or ""},
    )


@router.get("/api", summary="API: List active partners/vendors")
async def list_vendors_api():
    collection = get_collection("vendors")
    vendors = await collection.find({"$or": [{"status": "active"}, {"is_active": True}]}).to_list(length=100)
    return [_prepare_vendor(vendor) for vendor in vendors]


@router.post("/", status_code=status.HTTP_201_CREATED, summary="Create a vendor API")
async def create_vendor(
    name: str = Form(...),
    slug: str = Form(...),
    email: str = Form(...),
    phone: str = Form(None),
    description: str = Form(None),
    logo: UploadFile = File(None),
    admin: dict = Depends(require_admin),
):
    collection = get_collection("vendors")

    final_slug = _slugify(slug)
    if await collection.find_one({"slug": final_slug}):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"A vendor with slug '{final_slug}' already exists.",
        )

    logo_url: str | None = None
    if logo and logo.filename:
        logo_url = await image_engine.process(file=logo, slug=f"{final_slug}-logo")

    vendor = VendorModel(
        name=name,
        slug=final_slug,
        email=email.lower().strip(),
        phone=phone,
        description=description,
        logo_url=logo_url,
    )

    doc = vendor.model_dump(by_alias=True, exclude={"id"})
    doc.update({
        "type": "vendor",
        "category": "activity",
        "status": "pending",
        "public_visibility": False,
        "created_at": datetime.now(timezone.utc),
        "updated_at": datetime.now(timezone.utc),
    })
    result = await collection.insert_one(doc)
    return {"id": str(result.inserted_id), "slug": final_slug}


@router.get("/activate", response_class=HTMLResponse)
async def activate_vendor_page(request: Request, token: str):
    """Landing page for vendor activation via email link."""
    from app.core.security import decode_access_token

    try:
        payload = decode_access_token(token)
        email = payload.get("sub")
        if not email:
            raise ValueError("Invalid token payload")
    except Exception:
        return HTMLResponse(content="Invalid or expired activation link.", status_code=400)

    collection = get_collection("vendors")
    vendor = await collection.find_one({"email": email, "invitation_token": token})

    if not vendor:
        return HTMLResponse(content="Vendor not found or already activated.", status_code=404)

    if vendor.get("invitation_expires_at"):
        expires_at = vendor["invitation_expires_at"]
        if expires_at.replace(tzinfo=timezone.utc) < datetime.now(timezone.utc):
            return HTMLResponse(content="This invitation link has expired.", status_code=400)

    return templates.TemplateResponse(
        "admin/vendor_activate.html",
        {"request": request, "vendor": vendor, "token": token},
    )


@router.post("/activate", response_class=HTMLResponse)
async def process_activation(
    request: Request,
    token: str = Form(...),
    password: str = Form(...),
    confirm_password: str = Form(...),
):
    """Process the final activation of a vendor and set their password."""
    from app.core.security import decode_access_token, hash_password

    if password != confirm_password:
        return HTMLResponse(content="Passwords do not match.", status_code=400)

    if len(password) < 8:
        return HTMLResponse(content="Password must be at least 8 characters.", status_code=400)

    try:
        payload = decode_access_token(token)
        email = payload.get("sub")
    except Exception:
        raise HTTPException(400, "Invalid or expired token.")

    collection = get_collection("vendors")
    hashed = hash_password(password)

    result = await collection.update_one(
        {"email": email, "invitation_token": token},
        {
            "$set": {
                "is_active": True,
                "status": "active",
                "hashed_password": hashed,
                "updated_at": datetime.now(timezone.utc),
            },
            "$unset": {"invitation_token": "", "invitation_expires_at": ""},
        },
    )

    if result.modified_count == 0:
        raise HTTPException(404, "Activation failed. Account may already be active.")

    return templates.TemplateResponse("admin/vendor_activated_success.html", {"request": request})


@router.get("/{slug}/edit", response_class=HTMLResponse, summary="Admin: Edit partner/vendor form")
async def edit_vendor_page(request: Request, slug: str, admin: dict = Depends(require_admin)):
    collection = get_collection("vendors")
    vendor = await collection.find_one({"slug": slug})
    if not vendor:
        raise HTTPException(status_code=404, detail="Vendor not found.")
    vendor = _prepare_vendor(vendor)
    return templates.TemplateResponse(
        "admin/vendor_form.html",
        _vendor_context(
            request,
            admin,
            title=f"Edit {vendor['name']} — Bro Dewata Admin",
            mode="edit",
            vendor=vendor,
            error=None,
        ),
    )


@router.post("/{slug}/edit", response_class=HTMLResponse, summary="Admin: Update partner/vendor")
async def update_vendor_from_admin(
    request: Request,
    slug: str,
    name: str = Form(...),
    new_slug: str = Form("", alias="slug"),
    type: str = Form("vendor"),
    category: str = Form("other"),
    status_value: str = Form("pending", alias="status"),
    public_visibility: str | None = Form(None),
    contact_person: str | None = Form(None),
    email: str | None = Form(None),
    phone: str | None = Form(None),
    whatsapp: str | None = Form(None),
    website: str | None = Form(None),
    instagram: str | None = Form(None),
    address: str | None = Form(None),
    description: str | None = Form(None),
    internal_notes: str | None = Form(None),
    logo: UploadFile = File(None),
    admin: dict = Depends(require_admin),
):
    collection = get_collection("vendors")
    vendor = await collection.find_one({"slug": slug})
    if not vendor:
        raise HTTPException(status_code=404, detail="Vendor not found.")

    final_slug = _slugify(new_slug or name)
    if final_slug != slug and await collection.find_one({"slug": final_slug}):
        prepared_vendor = _prepare_vendor(vendor)
        prepared_vendor.update({"name": name, "slug": new_slug or slug})
        context = _vendor_context(
            request,
            admin,
            title=f"Edit {vendor.get('name', 'Vendor')} — Bro Dewata Admin",
            mode="edit",
            vendor=prepared_vendor,
            error="Slug already exists on another vendor.",
        )
        return templates.TemplateResponse("admin/vendor_form.html", context, status_code=400)

    email_clean = _clean_optional(email)
    if email_clean:
        duplicate_email = await collection.find_one({"email": email_clean.lower(), "slug": {"$ne": slug}})
        if duplicate_email:
            prepared_vendor = _prepare_vendor(vendor)
            context = _vendor_context(
                request,
                admin,
                title=f"Edit {vendor.get('name', 'Vendor')} — Bro Dewata Admin",
                mode="edit",
                vendor=prepared_vendor,
                error="Email already exists on another vendor.",
            )
            return templates.TemplateResponse("admin/vendor_form.html", context, status_code=400)

    logo_url = vendor.get("logo_url")
    if logo and logo.filename:
        logo_url = await image_engine.process(file=logo, slug=f"{final_slug}-logo")

    normalised_status = _normalise_status(status_value)
    update_doc = {
        "name": name.strip(),
        "slug": final_slug,
        "type": _normalise_type(type),
        "category": _normalise_category(category),
        "vendor_type": "TRANSPORT" if _normalise_category(category) == "transport" else "ACTIVITY",
        "status": normalised_status,
        "is_active": normalised_status == "active",
        "public_visibility": _bool_from_form(public_visibility),
        "contact_person": _clean_optional(contact_person),
        "email": email_clean.lower() if email_clean else None,
        "phone": _clean_optional(phone),
        "whatsapp": _clean_optional(whatsapp),
        "website": _clean_optional(website),
        "instagram": _clean_optional(instagram),
        "address": _clean_optional(address),
        "description": _clean_optional(description),
        "internal_notes": _clean_optional(internal_notes),
        "logo_url": logo_url,
        "updated_at": datetime.now(timezone.utc),
    }
    await collection.update_one({"slug": slug}, {"$set": update_doc})

    if final_slug != slug:
        products_col = get_collection("products")
        await products_col.update_many({"vendor_slug": slug}, {"$set": {"vendor_slug": final_slug}})

    return RedirectResponse(url=f"/admin/vendors/{final_slug}?updated=1", status_code=303)


@router.post("/{slug}/status", response_class=HTMLResponse, summary="Admin: Update vendor status")
async def update_vendor_status(
    slug: str,
    status_value: str = Form(..., alias="status"),
    admin: dict = Depends(require_admin),
):
    collection = get_collection("vendors")
    normalised_status = _normalise_status(status_value)
    result = await collection.update_one(
        {"slug": slug},
        {"$set": {"status": normalised_status, "is_active": normalised_status == "active", "updated_at": datetime.now(timezone.utc)}},
    )
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Vendor not found.")
    return RedirectResponse(url=f"/admin/vendors/{slug}?status_updated=1", status_code=303)


@router.get("/{slug}", response_class=HTMLResponse, summary="Admin: Vendor detail UI")
async def get_vendor_ui(request: Request, slug: str, admin: dict = Depends(require_admin)):
    """Render the vendor detail management UI."""
    collection = get_collection("vendors")
    vendor = await collection.find_one({"slug": slug})
    if not vendor:
        raise HTTPException(status_code=404, detail="Vendor not found.")

    vendor = _prepare_vendor(vendor)

    products_col = get_collection("products")
    products = await products_col.find({"vendor_slug": slug}).sort("updated_at", -1).to_list(length=100)

    cats_col = get_collection("master_categories")
    cats = await cats_col.find({}).to_list(length=100)
    cat_map = {c.get("id") or c.get("id_slug"): c for c in cats}

    tiers_col = get_collection("master_tiers")
    tiers_docs = await tiers_col.find({}).to_list(length=100)

    tier_map = {}
    for tier in tiers_docs:
        tier_id = tier.get("id")
        tier_slug = tier.get("id_slug")
        tier_obj_id = str(tier.get("_id"))
        if tier_id:
            tier_map[str(tier_id).lower()] = tier
        if tier_slug:
            tier_map[str(tier_slug).lower()] = tier
        tier_map[tier_obj_id] = tier

    for product in products:
        product["_id"] = str(product.get("_id"))
        cat_id = product.get("category_id")
        if cat_id in cat_map:
            product["category"] = cat_map[cat_id]

        tier_doc = None
        if product.get("transport") and product["transport"].get("tier"):
            tier_id = str(product["transport"]["tier"]).lower()
            tier_doc = tier_map.get(tier_id) or tier_map.get(product["transport"]["tier"])
            if tier_doc:
                product["tier"] = tier_doc

        starting_price = None
        currency = "IDR"
        pricing_source = None
        tier_label = None

        if tier_doc:
            tier_label = tier_doc.get("label")
            pricing = tier_doc.get("pricing") or {}
            currency = pricing.get("currency", "IDR")
            candidates = []
            service_types = product.get("service_types") or []

            distance = pricing.get("distance") or {}
            if any(st in service_types for st in ["airport_transfer", "airport_dropoff", "drop_off"]):
                try:
                    min_charge_val = float(distance.get("min_charge"))
                    if min_charge_val > 0:
                        candidates.append(min_charge_val)
                except (ValueError, TypeError):
                    pass

            hourly = pricing.get("hourly") or {}
            if "tour_6h" in service_types:
                try:
                    price_6h_val = float(hourly.get("price_6h"))
                    if price_6h_val > 0:
                        candidates.append(price_6h_val)
                except (ValueError, TypeError):
                    pass

            if "tour_12h" in service_types:
                try:
                    price_12h_val = float(hourly.get("price_12h"))
                    if price_12h_val > 0:
                        candidates.append(price_12h_val)
                except (ValueError, TypeError):
                    pass

            if candidates:
                starting_price = min(candidates)
                pricing_source = "tier"

        if starting_price is None:
            legacy_pricing = product.get("pricing") or {}
            legacy_val = legacy_pricing.get("min_charge") or legacy_pricing.get("base_price") or product.get("base_price")
            if legacy_val:
                try:
                    legacy_price_val = float(legacy_val)
                    if legacy_price_val > 0:
                        starting_price = legacy_price_val
                        currency = legacy_pricing.get("currency", product.get("currency", "IDR"))
                        pricing_source = "legacy"
                except (ValueError, TypeError):
                    pass

        product["starting_price"] = starting_price
        product["currency"] = currency
        product["pricing_source"] = pricing_source
        product["tier_label"] = tier_label

    return templates.TemplateResponse(
        "admin/vendor_detail.html",
        _vendor_context(
            request,
            admin,
            title=f"{vendor['name']} — Bro Dewata Admin",
            vendor=vendor,
            products=products,
        ),
    )
