"""
Vendor Portal router — profile management and dashboard.
"""

from fastapi import APIRouter, Depends, Request, HTTPException, Form, File, UploadFile
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from typing import Optional
from datetime import datetime
from app.core.image_engine import process_logo_to_webp

from app.core.auth import require_user
from app.core.database import get_collection

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")

def normalize_phone(phone: Optional[str]) -> Optional[str]:
    """Normalize phone number to +62 standard."""
    if not phone:
        return None
    # Remove all non-numeric characters
    digits = "".join(c for c in phone if c.isdigit())
    if not digits:
        return None
    
    if digits.startswith("0"):
        digits = "62" + digits[1:]
    elif digits.startswith("8"):
        digits = "62" + digits
    elif digits.startswith("62"):
        pass
    else:
        # Fallback or assume other country code? For now, assume ID if it looks like a local number
        if len(digits) >= 9 and len(digits) <= 13:
            digits = "62" + digits
            
    return "+" + digits

@router.get("/profile", response_class=HTMLResponse, summary="Vendor: Profile page")
async def vendor_profile(request: Request, user: dict = Depends(require_user)):
    """Render the vendor's own profile page."""
    if user.get("role") != "vendor":
        # If an admin lands here, we could either show them the page or redirect.
        # For now, let's strictly require vendor role or handle admin view.
        pass
    
    slug = user.get("slug")
    if not slug:
        raise HTTPException(status_code=400, detail="Vendor identity missing in session.")
        
    collection = get_collection("vendors")
    vendor = await collection.find_one({"slug": slug})
    if not vendor:
        raise HTTPException(status_code=404, detail="Vendor profile not found.")
        
    # Coerce ID
    vendor["_id"] = str(vendor["_id"])
    
    return templates.TemplateResponse("vendor/profile.html", {
        "request": request,
        "title": f"My Profile — {vendor['name']}",
        "vendor": vendor,
        "user": user
    })


@router.get("/profile/edit", response_class=HTMLResponse)
async def edit_vendor_profile_form(request: Request, user: dict = Depends(require_user)):
    """Return the edit form partial."""
    slug = user.get("slug")
    collection = get_collection("vendors")
    vendor = await collection.find_one({"slug": slug})
    
    return templates.TemplateResponse("vendor/partials/edit_profile_form.html", {
        "request": request,
        "vendor": vendor
    })


@router.post("/profile/update", response_class=HTMLResponse)
async def update_vendor_profile(
    request: Request,
    name: str = Form(...),
    phone: Optional[str] = Form(None),
    description: Optional[str] = Form(None),
    logo: Optional[UploadFile] = File(None),
    user: dict = Depends(require_user)
):
    """Handle profile update and return the updated profile view or a success partial."""
    slug = user.get("slug")
    collection = get_collection("vendors")
    
    # Normalize phone
    normalized_phone = normalize_phone(phone)
    
    update_data = {
        "name": name,
        "phone": normalized_phone,
        "description": description,
        "updated_at": datetime.now()
    }

    # Handle logo upload
    if logo and logo.filename:
        try:
            logo_url = await process_logo_to_webp(logo)
            update_data["logo_url"] = logo_url
        except Exception:
            # For now, just log and continue without logo update
            print("Logo processing failed")
    
    await collection.update_one({"slug": slug}, {"$set": update_data})
    
    # After update, we can either redirect or return the updated profile UI.
    # To keep it simple with HTMX, we'll redirect back to profile.
    from fastapi.responses import RedirectResponse
    return RedirectResponse(url="/admin/vendor/profile", status_code=303)
@router.get("/experiences/add", response_class=HTMLResponse)
async def add_experience_page(
    request: Request, 
    vendor_slug: Optional[str] = None,
    user: dict = Depends(require_user)
):
    """Render the page to add a new experience."""
    # Fetch categories and regions for the form
    categories_col = get_collection("master_categories")
    regions_col = get_collection("master_regions")
    tiers_col = get_collection("master_tiers")
    vendors_col = get_collection("vendors")
    
    # Programmatically ensure 'transport' category is available
    transport_cat = await categories_col.find_one({"id": "transport"})
    if not transport_cat:
        await categories_col.insert_one({
            "id": "transport",
            "label": "Transport",
            "description": "Standard & premium private transport services.",
            "is_active": True
        })
        
    categories = await categories_col.find().to_list(length=100)
    regions = await regions_col.find().to_list(length=100)
    tiers = await tiers_col.find({"is_active": {"$ne": False}}).to_list(length=100)
    
    # Determine which vendor context to use
    active_vendor = None
    if user.get("role") in ["admin", "super_admin"] and vendor_slug:
        # Admin is adding on behalf of a vendor
        vendor_doc = await vendors_col.find_one({"slug": vendor_slug})
        if vendor_doc:
            active_vendor = vendor_doc
    else:
        # Vendor is adding for themselves
        # Even if we have it in the token, fetch from DB for latest vendor_type
        vendor_doc = await vendors_col.find_one({"email": user["sub"]})
        if vendor_doc:
            active_vendor = vendor_doc

    if active_vendor:
        active_vendor["id"] = str(active_vendor.get("_id", ""))
    else:
        # Fallback to user payload if not found (shouldn't happen)
        active_vendor = user
    
    return templates.TemplateResponse(
        "vendor/add_experience.html",
        {
            "request": request,
            "user": user,
            "vendor": active_vendor,
            "categories": categories,
            "regions": regions,
            "tiers": tiers,
            "product": None,
            "title": "Add New Experience — Bro Dewata"
        }
    )


@router.get("/experiences/{product_slug}/edit", response_class=HTMLResponse)
async def edit_experience_page(
    request: Request, 
    product_slug: str,
    success: Optional[str] = None,
    user: dict = Depends(require_user)
):
    """Render the page to edit an existing experience."""
    products_col = get_collection("products")
    product = await products_col.find_one({"slug": product_slug})
    if not product:
        raise HTTPException(status_code=404, detail="Experience not found.")
        
    vendor_slug = product.get("vendor_slug")
    
    # Fetch categories and regions for the form
    categories_col = get_collection("master_categories")
    regions_col = get_collection("master_regions")
    tiers_col = get_collection("master_tiers")
    vendors_col = get_collection("vendors")

    if user.get("role") not in ["admin", "super_admin"]:
        if user.get("role") != "vendor":
            raise HTTPException(status_code=403, detail="Only admins or vendors can edit experiences.")

        current_vendor_slug = str(user.get("slug") or "").strip()
        if not current_vendor_slug:
            current_vendor = await vendors_col.find_one({"email": user.get("sub")})
            current_vendor_slug = str((current_vendor or {}).get("slug") or "").strip()

        if not current_vendor_slug or current_vendor_slug != str(vendor_slug or "").strip():
            raise HTTPException(status_code=403, detail="You can only edit your own experience.")
    
    # Programmatically ensure 'transport' category is available
    transport_cat = await categories_col.find_one({"id": "transport"})
    if not transport_cat:
        await categories_col.insert_one({
            "id": "transport",
            "label": "Transport",
            "description": "Standard & premium private transport services.",
            "is_active": True
        })
        
    categories = await categories_col.find().to_list(length=100)
    regions = await regions_col.find().to_list(length=100)
    tiers = await tiers_col.find({"is_active": {"$ne": False}}).to_list(length=100)
    
    vendor_doc = await vendors_col.find_one({"slug": vendor_slug})
    if vendor_doc:
        vendor_doc["id"] = str(vendor_doc.get("_id", ""))
    
    return templates.TemplateResponse(
        "vendor/add_experience.html",
        {
            "request": request,
            "user": user,
            "vendor": vendor_doc,
            "categories": categories,
            "regions": regions,
            "tiers": tiers,
            "product": product,
            "success": success,
            "title": f"Edit {product['name']} — Bro Dewata"
        }
    )
