"""
Bro Dewata – Boutique Tourism Marketplace
Main application entry point.
"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Depends, Request
from fastapi.middleware.cors import CORSMiddleware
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
    from app.services.driver_assignment_service import (
        initialize_assignment_indexes,
        start_assignment_timeout_worker,
        stop_assignment_timeout_worker,
    )
    await DriverService.initialize_indexes()
    await initialize_assignment_indexes()
    start_assignment_timeout_worker()
    yield
    await stop_assignment_timeout_worker()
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

from app.core.config import settings

cors_origins = [
    origin.strip()
    for origin in str(settings.CORS_ALLOW_ORIGINS or "*").split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins or ["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Static files (uploads, css, js, …)
app.mount("/static", StaticFiles(directory="static"), name="static")

# Jinja2 templates
templates = Jinja2Templates(directory="app/templates")
templates.env.globals["BASE_URL"] = settings.BASE_URL

@app.exception_handler(RedirectException)
async def redirect_exception_handler(request: Request, exc: RedirectException):
    return RedirectResponse(url=exc.url)

# ---------------------------------------------------------------------------
# Routers
# ---------------------------------------------------------------------------

from app.core.auth import require_admin

from app.routes import vendors, master_data, product_factory, admin, vendor_portal, admin_experiences, admin_products, admin_packages, admin_rental, admin_rental_delete_patch, public_transportation_routes, public_airport_transfer_routes, airport_transfer_result_whatsapp_patch, public_destinations, driver_api, admin_drivers  # noqa: F401
app.include_router(vendors.router, prefix="/admin/vendors", tags=["Admin Vendors"])
app.include_router(master_data.router, prefix="/admin/master-data", tags=["Master Data"])
app.include_router(product_factory.router, prefix="/products", tags=["Product Factory"])
app.include_router(product_factory.manager_router, prefix="/admin/products", tags=["Admin Product Factory"])
app.include_router(admin.router, prefix="/admin", tags=["Admin"])
app.include_router(admin_products.router, tags=["Admin Products"])
app.include_router(admin_packages.router, tags=["Admin Packages"])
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
    source = doc.get("source") or {}
    for value in [source.get("rating"), doc.get("rating")]:
        try:
            rating = float(value or 0)
            if rating > 0:
                return rating
        except (TypeError, ValueError):
            continue
    return 0.0


def _property_reviews(doc: dict) -> int:
    source = doc.get("source") or {}
    for value in [source.get("user_ratings_total"), doc.get("user_ratings_total"), doc.get("reviews")]:
        try:
            reviews = int(value or 0)
            if reviews > 0:
                return reviews
        except (TypeError, ValueError):
            continue
    return 0


def _property_has_images(doc: dict) -> bool:
    images = doc.get("images") or []
    cover_url = doc.get("cover_url")
    return bool(cover_url or images)


def _property_card(doc: dict) -> dict:
    images = doc.get("images") or []
    image = doc.get("cover_url") or (images[0] if images else None)
    return {
        "name": doc.get("nama_tempat") or doc.get("name") or doc.get("slug") or "Bali Destination",
        "slug": doc.get("slug") or "",
        "type": _home_label(_property_type(doc), "Destination"),
        "image": _home_image_url(image) or "/static/images/placeholder-destination.webp",
        "rating": _property_rating(doc),
        "reviews": _property_reviews(doc),
        "href": f"/destinations/{_property_type(doc) or 'destination'}/{doc.get('slug')}" if doc.get("slug") else "#",
    }


@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    featured_destinations = []
    try:
        properties = await get_collection("properties").find(
            {
                "is_published": {"$ne": False},
                "$or": [
                    {"source.rating": {"$gte": 4}},
                    {"rating": {"$gte": 4}},
                ],
            }
        ).sort([("source.rating", -1), ("source.user_ratings_total", -1)]).limit(40).to_list(length=40)
        featured_destinations = [
            _property_card(doc)
            for doc in properties
            if _property_reviews(doc) >= 50 and _property_has_images(doc)
        ][:8]
    except Exception as exc:
        logger.warning("Failed to load featured destinations: %s", exc)

    products = []
    try:
        product_docs = await get_collection("products").find({"is_published": {"$ne": False}}).sort("updated_at", -1).limit(8).to_list(length=8)
        for doc in product_docs:
            transport = doc.get("transport") or {}
            image = doc.get("cover_url") or transport.get("exterior_photo_url") or ((doc.get("images") or [None])[0])
            products.append({
                "name": doc.get("name") or "Bro Dewata Experience",
                "type": _home_label(doc.get("category_id") or doc.get("category"), "Experience"),
                "image": _home_image_url(image) or "/static/images/placeholder-product.webp",
                "price": _home_price(doc.get("pricing")),
                "href": f"/products/{doc.get('slug')}" if doc.get("slug") else "#",
            })
    except Exception as exc:
        logger.warning("Failed to load products: %s", exc)

    return templates.TemplateResponse(
        "index.html",
        {
            "request": request,
            "title": "Bro Dewata — Curated Bali Travel, Transport & Experiences",
            "featured_destinations": featured_destinations,
            "products": products,
        },
    )
