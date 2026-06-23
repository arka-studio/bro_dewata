"""
Bro Dewata – Boutique Tourism Marketplace
Main application entry point.
"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.core.database import connect_to_mongo, close_mongo_connection, get_collection
from app.routes import vendors, master_data, product_factory, admin, vendor_portal, admin_experiences, admin_products, admin_packages

logger = logging.getLogger(__name__)
from app.core.auth import require_admin, RedirectException


# ---------------------------------------------------------------------------
# Lifespan: DB connect / disconnect
# ---------------------------------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage startup and shutdown events."""
    await connect_to_mongo()
    from app.services.driver_service import DriverService
    await DriverService.initialize_indexes()
    yield
    await close_mongo_connection()


# ---------------------------------------------------------------------------
# Application factory
# ---------------------------------------------------------------------------

app = FastAPI(
    title="Bro Dewata – Boutique Tourism Marketplace",
    description="API & SSR backend for the Bro Dewata platform.",
    version="0.1.0",
    lifespan=lifespan,
)

# Static files (uploads, css, js, …)
app.mount("/static", StaticFiles(directory="static"), name="static")

# Jinja2 templates
templates = Jinja2Templates(directory="app/templates")
from app.core.config import settings
templates.env.globals["BASE_URL"] = settings.BASE_URL

@app.exception_handler(RedirectException)
async def redirect_exception_handler(request: Request, exc: RedirectException):
    return RedirectResponse(url=exc.url)

# ---------------------------------------------------------------------------
# Routers
# ---------------------------------------------------------------------------

from app.core.auth import require_admin

from app.routes import vendors, master_data, product_factory, admin, vendor_portal, admin_experiences, admin_products, admin_packages, admin_bookings, public_destinations, driver_api, admin_drivers
app.include_router(vendors.router, prefix="/admin/vendors", tags=["Admin Vendors"])
app.include_router(master_data.router, prefix="/admin/master-data", tags=["Master Data"])
app.include_router(product_factory.router, prefix="/products", tags=["Product Factory"])
app.include_router(admin.router, prefix="/admin", tags=["Admin"])
app.include_router(admin_products.router, tags=["Admin Products"])
app.include_router(admin_packages.router, tags=["Admin Packages"])
app.include_router(admin_bookings.router, tags=["Admin Bookings"])
app.include_router(vendor_portal.router, prefix="/admin/vendor", tags=["Vendor Portal"])
app.include_router(admin_experiences.router, prefix="/admin/experiences", tags=["Admin Experiences"])
app.include_router(public_destinations.router, prefix="/destinations", tags=["Public Destinations"])
app.include_router(driver_api.router, prefix="/api/driver", tags=["Driver API"])
app.include_router(admin_drivers.router, prefix="/api/admin", tags=["Admin Drivers"])


# ---------------------------------------------------------------------------
# Health-check
# ---------------------------------------------------------------------------

@app.get("/health", tags=["Health"])
async def health_check():
    """Simple liveness probe."""
    return {"status": "ok", "service": "bro-dewata"}


# ---------------------------------------------------------------------------
# Root – renders the Jinja2 base layout
# ---------------------------------------------------------------------------

def _home_image_url(path: str | None) -> str | None:
    if not path:
        return None
    if path.startswith(("http://", "https://", "/")):
        return path
    return f"/{path}"


def _home_price(pricing: dict | None) -> float | None:
    pricing = pricing or {}
    for key in ["min_charge", "base_price", "price_6h", "price_10h", "price_12h"]:
        value = pricing.get(key)
        if value not in (None, "", 0):
            return value
    return None


def _home_label(value: str | None, fallback: str = "Experience") -> str:
    if not value:
        return fallback
    return str(value).replace("_", " ").replace("-", " ").title()


def _property_type(doc: dict) -> str | None:
    t = doc.get("tipe_produk")
    return str(t).strip() if t else None


def _property_rating(doc: dict) -> float:
    try:
        if doc.get("rating") is not None:
            return float(doc.get("rating"))
    except (ValueError, TypeError):
        pass
    
    source = doc.get("source") or {}
    try:
        if source.get("rating") is not None:
            return float(source.get("rating"))
    except (ValueError, TypeError):
        pass
    
    return 0.0


def _property_review_count(doc: dict) -> int:
    try:
        if doc.get("user_ratings_total") is not None:
            return int(doc.get("user_ratings_total"))
        if doc.get("user_rating_count") is not None:
            return int(doc.get("user_rating_count"))
    except (ValueError, TypeError):
        pass
    
    source = doc.get("source") or {}
    try:
        if source.get("user_ratings_total") is not None:
            return int(source.get("user_ratings_total"))
        if source.get("user_rating_count") is not None:
            return int(source.get("user_rating_count"))
    except (ValueError, TypeError):
        pass
    
    return 0


def _property_cover_image(doc: dict) -> str | None:
    cover = doc.get("cover_url")
    if cover:
        return cover
    images = doc.get("images") or []
    if images and isinstance(images, list) and images[0]:
        return images[0]
    return None


def _property_has_valid_image(doc: dict) -> bool:
    return bool(_property_cover_image(doc))


async def _popular_categories_from_properties(limit: int = 8) -> list[dict]:
    properties_col = get_collection("properties")
    docs = await properties_col.find(
        {"is_published": {"$ne": False}, "tipe_produk": {"$nin": [None, ""]}},
        {"tipe_produk": 1, "rating": 1, "source": 1}
    ).to_list(length=2000)
    
    type_stats = {}
    for doc in docs:
        ptype = _property_type(doc)
        if not ptype:
            continue
        rating = _property_rating(doc)
        if ptype not in type_stats:
            type_stats[ptype] = {"count": 0, "max_rating": 0.0}
        type_stats[ptype]["count"] += 1
        if rating > type_stats[ptype]["max_rating"]:
            type_stats[ptype]["max_rating"] = rating
            
    sorted_types = sorted(type_stats.items(), key=lambda x: (x[1]["count"], x[1]["max_rating"]), reverse=True)
    
    results = []
    for ptype, stats in sorted_types[:limit]:
        results.append({
            "id": ptype,
            "label": _home_label(ptype),
            "description": f"Explore {stats['count']} {_home_label(ptype)} experiences in Bali."
        })
    
    logger.info("[Home Popular Categories] selected=%d types=%s", len(results), [r["id"] for r in results])
    return results


async def _popular_destinations_from_properties(limit: int = 6) -> list[dict]:
    properties_col = get_collection("properties")
    docs = await properties_col.find(
        {"is_published": {"$ne": False}, "tipe_produk": {"$nin": [None, ""]}}
    ).to_list(length=2000)
    
    candidates = []
    for doc in docs:
        if not _property_has_valid_image(doc):
            continue
        rating = _property_rating(doc)
        reviews = _property_review_count(doc)
        if rating < 4.0 or reviews < 30:
            continue
        doc["_parsed_rating"] = rating
        doc["_parsed_reviews"] = reviews
        candidates.append(doc)
