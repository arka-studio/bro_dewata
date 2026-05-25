"""
Master Data router.

Reference data: categories, regions, activity types, currencies.
All data is stored in and served from MongoDB collections.
Collections auto-seed with default values on first access if empty.
"""

from fastapi import APIRouter, HTTPException, status, Request, Form, UploadFile, File, Query
from app.core import image_engine
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from app.core.database import get_collection

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")

# ── Default seed data ─────────────────────────────────────────────────────────

_DEFAULT_CATEGORIES = [
    {"id": "water-sports",    "label": "Water Sports",         "is_active": True, "is_popular": False},
    {"id": "cultural-tour",   "label": "Cultural Tour",        "is_active": True, "is_popular": False},
    {"id": "eco-trekking",    "label": "Eco Trekking",         "is_active": True, "is_popular": False},
    {"id": "culinary",        "label": "Culinary Experience",  "is_active": True, "is_popular": False},
    {"id": "wellness",        "label": "Wellness & Spa",       "is_active": True, "is_popular": False},
]

_DEFAULT_REGIONS = [
    {"id": "seminyak",  "label": "Seminyak",  "is_active": True},
    {"id": "ubud",      "label": "Ubud",      "is_active": True},
    {"id": "canggu",    "label": "Canggu",    "is_active": True},
    {"id": "uluwatu",   "label": "Uluwatu",   "is_active": True},
    {"id": "nusa-dua",  "label": "Nusa Dua",  "is_active": True},
]

_DEFAULT_TIERS = [
    {"id": "standard", "label": "Standard", "is_active": True, "description": "Avanza, Xenia, dsb."},
    {"id": "premium",  "label": "Premium",  "is_active": True, "description": "Innova, Fortuner, dsb."},
    {"id": "luxury",   "label": "Luxury",   "is_active": True, "description": "Alphard, Vellfire, dsb."},
]


# ── Helpers ───────────────────────────────────────────────────────────────────

async def _seed_if_empty(collection_name: str, seed_data: list) -> None:
    """Insert seed documents if the collection is empty."""
    col = get_collection(collection_name)
    if await col.count_documents({}) == 0:
        await col.insert_many(seed_data)


def _strip_mongo_id(doc: dict) -> dict:
    """Remove the internal _id field before returning to the client."""
    doc.pop("_id", None)
    return doc


# ── Routes ────────────────────────────────────────────────────────────────────

@router.get("/categories", response_class=HTMLResponse, summary="List activity categories")
async def list_categories(request: Request, popular: str = Query("all")):
    """Return all active activity categories from MongoDB."""
    await _seed_if_empty("master_categories", _DEFAULT_CATEGORIES)
    col = get_collection("master_categories")
    query = {}
    if popular == "popular":
        query["is_popular"] = True
    elif popular == "not_popular":
        query["is_popular"] = {"$ne": True}
    elif popular != "all":
        raise HTTPException(status_code=400, detail="Invalid popular filter.")
    docs = await col.find(query).to_list(length=200)
    categories = []
    for d in docs:
        d["is_popular"] = d.get("is_popular") is True
        categories.append(_strip_mongo_id(d))
    
    return templates.TemplateResponse("admin/master_data/categories.html", {
        "request": request,
        "categories": categories,
        "current_popular": popular,
        "title": "Manage Categories — Bro Dewata"
    })


@router.get("/categories/add", response_class=HTMLResponse)
async def add_category_form(request: Request):
    """Return the add category modal form."""
    return templates.TemplateResponse("admin/master_data/partials/category_form_modal.html", {
        "request": request,
        "category": None
    })


@router.get("/categories/{category_id}/edit", response_class=HTMLResponse)
async def edit_category_form(request: Request, category_id: str):
    """Return the edit category modal form."""
    col = get_collection("master_categories")
    category = await col.find_one({"id": category_id})
    if not category:
        raise HTTPException(status_code=404, detail="Category not found.")
    category["is_popular"] = category.get("is_popular") is True
        
    return templates.TemplateResponse("admin/master_data/partials/category_form_modal.html", {
        "request": request,
        "category": category
    })


@router.post("/categories/{category_id}/update", response_class=HTMLResponse)
async def update_category(
    request: Request,
    category_id: str,
    label: str = Form(...),
    description: str = Form(None),
    is_popular: bool = Form(False)
):
    """Update an existing category in MongoDB."""
    col = get_collection("master_categories")
    
    update_data = {
        "label": label,
        "description": description,
        "is_popular": bool(is_popular)
    }
    
    await col.update_one({"id": category_id}, {"$set": update_data})
    
    response = HTMLResponse(status_code=204)
    response.headers["HX-Trigger"] = "categoryUpdated"
    return response


@router.post("/categories/register", response_class=HTMLResponse)
async def create_category(
    request: Request,
    id: str = Form(...),
    label: str = Form(...),
    description: str = Form(None),
    is_popular: bool = Form(False)
):
    """Register a new category in MongoDB."""
    col = get_collection("master_categories")
    
    # Check if ID already exists
    exists = await col.find_one({"id": id})
    if exists:
        raise HTTPException(status_code=400, detail="Category ID already exists.")
    
    new_cat = {
        "id": id,
        "label": label,
        "description": description,
        "is_active": True,
        "is_popular": bool(is_popular)
    }
    
    await col.insert_one(new_cat)
    
    # Return 204 or redirect or success message
    # To refresh the list, we can trigger a client-side event
    response = HTMLResponse(status_code=204)
    response.headers["HX-Trigger"] = "categoryAdded"
    return response


@router.get("/categories/{category_id}", summary="Get a category by ID")
async def get_category(category_id: str):
    col = get_collection("master_categories")
    doc = await col.find_one({"id": category_id})
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND,
                            detail=f"Category '{category_id}' not found.")
    doc["is_popular"] = doc.get("is_popular") is True
    return _strip_mongo_id(doc)


@router.get("/regions", response_class=HTMLResponse, summary="List Bali regions")
async def list_regions(request: Request):
    """Return all active Bali regions from MongoDB."""
    await _seed_if_empty("master_regions", _DEFAULT_REGIONS)
    col = get_collection("master_regions")
    docs = await col.find().to_list(length=200)
    regions = [_strip_mongo_id(d) for d in docs]

    return templates.TemplateResponse("admin/master_data/regions.html", {
        "request": request,
        "regions": regions,
        "title": "Manage Regions — Bro Dewata"
    })


@router.get("/regions/{region_id}", summary="Get a region by ID")
async def get_region(region_id: str):
    col = get_collection("master_regions")
    doc = await col.find_one({"id": region_id})
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND,
                            detail=f"Region '{region_id}' not found.")
    return _strip_mongo_id(doc)


@router.get("/tiers", response_class=HTMLResponse, summary="List service tiers")
async def list_tiers(request: Request):
    """Return all active service tiers from MongoDB."""
    await _seed_if_empty("master_tiers", _DEFAULT_TIERS)
    col = get_collection("master_tiers")
    docs = await col.find().to_list(length=200)
    tiers = [_strip_mongo_id(d) for d in docs]

    return templates.TemplateResponse("admin/master_data/tiers.html", {
        "request": request,
        "tiers": tiers,
        "title": "Manage Service Tiers — Bro Dewata"
    })


@router.get("/tiers/add", response_class=HTMLResponse)
async def add_tier_form(request: Request):
    """Return the add tier modal form."""
    return templates.TemplateResponse("admin/master_data/partials/tier_form_modal.html", {
        "request": request,
        "tier": None
    })


@router.post("/tiers/register", response_class=HTMLResponse)
async def create_tier(
    request: Request,
    id: str = Form(...),
    label: str = Form(...),
    description: str = Form(None),
    cover: UploadFile = File(None)
):
    """Register a new service tier in MongoDB."""
    col = get_collection("master_tiers")
    
    # Check if ID already exists
    exists = await col.find_one({"id": id})
    if exists:
        raise HTTPException(status_code=400, detail="Tier ID already exists.")
    
    cover_url = None
    if cover and cover.filename:
        cover_url = await image_engine.process_tier_image(cover, id)

    new_tier = {
        "id": id,
        "label": label,
        "description": description,
        "cover_url": cover_url,
        "is_active": True
    }
    
    await col.insert_one(new_tier)
    
    response = HTMLResponse(status_code=204)
    response.headers["HX-Trigger"] = "tierAdded"
    return response


@router.get("/tiers/{tier_id}/edit", response_class=HTMLResponse)
async def edit_tier_form(request: Request, tier_id: str):
    """Return the edit tier modal form."""
    col = get_collection("master_tiers")
    tier = await col.find_one({"id": tier_id})
    if not tier:
        raise HTTPException(status_code=404, detail="Tier not found.")
        
    return templates.TemplateResponse("admin/master_data/partials/tier_form_modal.html", {
        "request": request,
        "tier": tier
    })


@router.post("/tiers/{tier_id}/update", response_class=HTMLResponse)
async def update_tier(
    request: Request,
    tier_id: str,
    label: str = Form(...),
    description: str = Form(None),
    cover: UploadFile = File(None)
):
    """Update an existing service tier in MongoDB."""
    col = get_collection("master_tiers")
    
    update_data = {
        "label": label,
        "description": description
    }

    if cover and cover.filename:
        cover_url = await image_engine.process_tier_image(cover, tier_id)
        update_data["cover_url"] = cover_url
    
    await col.update_one({"id": tier_id}, {"$set": update_data})
    
    response = HTMLResponse(status_code=204)
    response.headers["HX-Trigger"] = "tierUpdated"
    return response

