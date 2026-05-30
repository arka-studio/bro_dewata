"""
Vendors router.

CRUD endpoints for vendor management.
Includes logo upload → image_engine processing.
"""

from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status, Request, Query, BackgroundTasks
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
import re

from app.core.database import get_collection
from app.models.vendor import VendorModel, VendorCreateSchema, VendorType
from app.services.image_engine import image_engine
from app.core.security import create_access_token
from app.services.email import email_service
from app.core.auth import require_admin

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")


@router.get("/", response_class=HTMLResponse, summary="Admin: List vendors UI")
async def list_vendors_ui(request: Request, status: str = Query("all"), admin: dict = Depends(require_admin)):
    """Render the vendors management UI with status filtering."""
    collection = get_collection("vendors")
    
    query = {}
    if status == "active":
        query = {"is_active": True}
    elif status == "pending":
        query = {"is_active": False}
        
    vendors = await collection.find(query).to_list(length=200)
    for v in vendors:
        v["_id"] = str(v["_id"])
    
    context = {
        "request": request,
        "title": "Manage Vendors — Bro Dewata Admin",
        "vendors": vendors,
        "current_status": status,
        "admin": getattr(request.state, 'admin', {"name": "Admin"})
    }

    # If HTMX request, return only the vendor list partial
    if request.headers.get("HX-Request"):
        return templates.TemplateResponse("admin/partials/vendor_list.html", context)
    
    return templates.TemplateResponse("admin/vendors.html", context)


@router.get("/add", response_class=HTMLResponse)
async def add_vendor_form(request: Request, admin: dict = Depends(require_admin)):
    """Return the add vendor modal form via HTMX."""
    return templates.TemplateResponse("admin/partials/vendor_form_modal.html", {"request": request})


@router.post("/register", response_class=HTMLResponse)
async def register_vendor(
    request: Request,
    background_tasks: BackgroundTasks,
    name: str = Form(...),
    email: str = Form(...),
    vendor_type: VendorType = Form(...),
    admin: dict = Depends(require_admin)
):
    """Handle vendor registration and send invitation."""
    collection = get_collection("vendors")
    
    # Simple slugify
    slug = re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')
    
    # Guard duplicate
    if await collection.find_one({"$or": [{"slug": slug}, {"email": email}]}):
        # In a real app, we'd return an HTMX error message
        raise HTTPException(status_code=409, detail="Vendor already exists.")

    # Generate Invitation JWT (48 hours)
    expires = timedelta(hours=48)
    token = create_access_token({"sub": email, "type": "invitation"}, expires_delta=expires)
    expires_at = datetime.now(timezone.utc) + expires

    vendor = VendorModel(
        name=name,
        slug=slug,
        email=email,
        vendor_type=vendor_type,
        is_active=False,
        invitation_token=token,
        invitation_expires_at=expires_at
    )

    await collection.insert_one(vendor.model_dump(by_alias=True, exclude={"id"}))
    
    # Send email in background
    background_tasks.add_task(email_service.send_invitation, name, email, token)
    
    # Return updated list or success message
    # For now, let's just trigger a list refresh via HTMX header
    return HTMLResponse(
        status_code=204, 
        headers={"HX-Trigger": "vendorAdded"}
    )


@router.patch("/{slug}/email", response_class=HTMLResponse)
async def update_vendor_email(request: Request, slug: str, email: str = Form(...), admin: dict = Depends(require_admin)):
    """Inline update vendor email."""
    collection = get_collection("vendors")
    await collection.update_one({"slug": slug}, {"$set": {"email": email}})
    return HTMLResponse(content=email)


@router.post("/{slug}/resend", response_class=HTMLResponse)
async def resend_invitation(request: Request, background_tasks: BackgroundTasks, slug: str, admin: dict = Depends(require_admin)):
    """Regenerate invitation token and update expiry."""
    collection = get_collection("vendors")
    vendor = await collection.find_one({"slug": slug})
    if not vendor:
        raise HTTPException(404)
        
    expires = timedelta(hours=48)
    token = create_access_token({"sub": vendor["email"], "type": "invitation"}, expires_delta=expires)
    expires_at = datetime.now(timezone.utc) + expires
    
    await collection.update_one(
        {"slug": slug}, 
        {"$set": {"invitation_token": token, "invitation_expires_at": expires_at}}
    )
    
    # Send email in background
    background_tasks.add_task(email_service.send_invitation, vendor["name"], vendor["email"], token)
    
    return HTMLResponse(content="Invitation Resent", headers={"HX-Trigger": "notificationSent"})


@router.get("/{slug}/edit-email-form", response_class=HTMLResponse)
async def edit_email_form(request: Request, slug: str, admin: dict = Depends(require_admin)):
    """Return the inline email edit form."""
    collection = get_collection("vendors")
    vendor = await collection.find_one({"slug": slug})
    if not vendor:
        raise HTTPException(404)
    return templates.TemplateResponse("admin/partials/email_edit_form.html", {
        "request": request, 
        "slug": slug, 
        "email": vendor["email"]
    })


@router.get("/api", summary="API: List all vendors")
async def list_vendors_api():
    collection = get_collection("vendors")
    vendors = await collection.find({"is_active": True}).to_list(length=100)
    # Coerce ObjectId → str
    for v in vendors:
        v["_id"] = str(v["_id"])
    return vendors


@router.post("/", status_code=status.HTTP_201_CREATED, summary="Create a vendor")
async def create_vendor(
    name: str = Form(...),
    slug: str = Form(...),
    email: str = Form(...),
    phone: str = Form(None),
    description: str = Form(None),
    logo: UploadFile = File(None),
    admin: dict = Depends(require_admin)
):
    collection = get_collection("vendors")

    # Duplicate slug guard
    if await collection.find_one({"slug": slug}):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"A vendor with slug '{slug}' already exists.",
        )

    logo_url: str | None = None
    if logo and logo.filename:
        logo_url = await image_engine.process(file=logo, slug=f"{slug}-logo")

    vendor = VendorModel(
        name=name,
        slug=slug,
        email=email,
        phone=phone,
        description=description,
        logo_url=logo_url,
    )

    result = await collection.insert_one(
        vendor.model_dump(by_alias=True, exclude={"id"})
    )
    return {"id": str(result.inserted_id), "slug": slug}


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
        
    # Check expiry
    if vendor.get("invitation_expires_at"):
        expires_at = vendor["invitation_expires_at"]
        if expires_at.replace(tzinfo=timezone.utc) < datetime.now(timezone.utc):
             return HTMLResponse(content="This invitation link has expired.", status_code=400)

    return templates.TemplateResponse("admin/vendor_activate.html", {
        "request": request,
        "vendor": vendor,
        "token": token
    })


@router.post("/activate", response_class=HTMLResponse)
async def process_activation(
    request: Request, 
    token: str = Form(...),
    password: str = Form(...),
    confirm_password: str = Form(...)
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
                "hashed_password": hashed
            },
            "$unset": {"invitation_token": "", "invitation_expires_at": ""}
        }
    )
    
    if result.modified_count == 0:
        raise HTTPException(404, "Activation failed. Account may already be active.")
        
    return templates.TemplateResponse("admin/vendor_activated_success.html", {"request": request})


@router.get("/{slug}", response_class=HTMLResponse, summary="Admin: Vendor detail UI")
async def get_vendor_ui(request: Request, slug: str, admin: dict = Depends(require_admin)):
    """Render the vendor detail management UI."""
    collection = get_collection("vendors")
    vendor = await collection.find_one({"slug": slug})
    if not vendor:
        raise HTTPException(status_code=404, detail="Vendor not found.")
    
    # Coerce ID
    vendor["_id"] = str(vendor["_id"])
    
    # Fetch associated products
    products_col = get_collection("products")
    products = await products_col.find({"vendor_slug": slug}).to_list(length=100)
    
    # Fetch categories and tiers for cover fallback
    cats_col = get_collection("master_categories")
    cats = await cats_col.find({}).to_list(length=100)
    cat_map = {c.get("id") or c.get("id_slug"): c for c in cats}

    tiers_col = get_collection("master_tiers")
    tiers_docs = await tiers_col.find({}).to_list(length=100)
    
    tier_map = {}
    for t in tiers_docs:
        t_id = t.get("id")
        t_slug = t.get("id_slug")
        t_obj_id = str(t.get("_id"))
        if t_id:
            tier_map[str(t_id).lower()] = t
        if t_slug:
            tier_map[str(t_slug).lower()] = t
        tier_map[t_obj_id] = t

    for p in products:
        p["_id"] = str(p["_id"])
        cat_id = p.get("category_id")
        if cat_id in cat_map:
            p["category"] = cat_map[cat_id]
        
        # Get tier document
        tier_doc = None
        if p.get("transport") and p["transport"].get("tier"):
            tier_id = str(p["transport"]["tier"]).lower()
            tier_doc = tier_map.get(tier_id)
            if not tier_doc:
                tier_doc = tier_map.get(p["transport"]["tier"])
            
            if tier_doc:
                p["tier"] = tier_doc
        
        starting_price = None
        currency = "IDR"
        pricing_source = None
        tier_label = None
        
        if tier_doc:
            tier_label = tier_doc.get("label")
            pricing = tier_doc.get("pricing") or {}
            currency = pricing.get("currency", "IDR")
            
            candidates = []
            service_types = p.get("service_types") or []
            
            # 1. Distance candidates: airport_transfer, airport_dropoff, drop_off
            distance = pricing.get("distance") or {}
            if any(st in service_types for st in ["airport_transfer", "airport_dropoff", "drop_off"]):
                min_charge = distance.get("min_charge")
                try:
                    min_charge_val = float(min_charge)
                    if min_charge_val > 0:
                        candidates.append(min_charge_val)
                except (ValueError, TypeError):
                    pass
            
            # 2. Hourly candidates: tour_6h
            hourly = pricing.get("hourly") or {}
            if "tour_6h" in service_types:
                price_6h = hourly.get("price_6h")
                try:
                    price_6h_val = float(price_6h)
                    if price_6h_val > 0:
                        candidates.append(price_6h_val)
                except (ValueError, TypeError):
                    pass
            
            # 3. Hourly candidates: tour_12h
            if "tour_12h" in service_types:
                price_12h = hourly.get("price_12h")
                try:
                    price_12h_val = float(price_12h)
                    if price_12h_val > 0:
                        candidates.append(price_12h_val)
                except (ValueError, TypeError):
                    pass
            
            if candidates:
                starting_price = min(candidates)
                pricing_source = "tier"
        
        # 8. Jangan pakai product pricing sebagai sumber utama
        # Fallback to product.pricing if no tier price could be computed
        if starting_price is None:
            legacy_pricing = p.get("pricing") or {}
            legacy_val = legacy_pricing.get("min_charge") or legacy_pricing.get("base_price")
            if legacy_val:
                try:
                    legacy_price_val = float(legacy_val)
                    if legacy_price_val > 0:
                        starting_price = legacy_price_val
                        currency = legacy_pricing.get("currency", "IDR")
                        pricing_source = "legacy"
                        # TODO: remove legacy product.pricing fallback after tier pricing migration is complete.
                except (ValueError, TypeError):
                    pass
        
        p["starting_price"] = starting_price
        p["currency"] = currency
        p["pricing_source"] = pricing_source
        p["tier_label"] = tier_label

    return templates.TemplateResponse(
        "admin/vendor_detail.html",
        {
            "request": request,
            "title": f"{vendor['name']} — Bro Dewata Admin",
            "vendor": vendor,
            "products": products,
            "admin": getattr(request.state, 'admin', {"name": "Admin"})
        }
    )
