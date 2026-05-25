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

from app.routes import vendors, master_data, product_factory, admin, vendor_portal, admin_experiences, admin_products, admin_packages, public_destinations
app.include_router(vendors.router, prefix="/admin/vendors", tags=["Admin Vendors"])
app.include_router(master_data.router, prefix="/admin/master-data", tags=["Master Data"])
app.include_router(product_factory.router, prefix="/products", tags=["Product Factory"])
app.include_router(admin.router, prefix="/admin", tags=["Admin"])
app.include_router(admin_products.router, tags=["Admin Products"])
app.include_router(admin_packages.router, tags=["Admin Packages"])
app.include_router(vendor_portal.router, prefix="/admin/vendor", tags=["Vendor Portal"])
app.include_router(admin_experiences.router, prefix="/admin/experiences", tags=["Admin Experiences"])
app.include_router(public_destinations.router, prefix="/destinations", tags=["Public Destinations"])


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


def _home_has_image(doc: dict) -> bool:
    images = doc.get("images") or []
    return bool(images and images[0])


def _home_sort_key(doc: dict) -> tuple:
    timestamp = doc.get("updated_at") or doc.get("created_at")
    try:
        timestamp_value = timestamp.timestamp()
    except AttributeError:
        timestamp_value = 0
    return (
        1 if doc.get("is_popular") is True else 0,
        1 if _home_has_image(doc) else 0,
        timestamp_value,
    )


async def _diverse_popular_properties(limit: int = 6) -> list[dict]:
    docs = await get_collection("properties").find(
        {"is_published": {"$ne": False}}
    ).to_list(length=500)
    docs.sort(key=_home_sort_key, reverse=True)

    groups: dict[str, list[dict]] = {}
    for doc in docs:
        tipe = str(doc.get("tipe_produk") or "destination").strip() or "destination"
        groups.setdefault(tipe, []).append(doc)

    selected = []
    used_slugs = set()
    for tipe in sorted(groups.keys(), key=lambda key: _home_sort_key(groups[key][0]), reverse=True):
        if len(selected) >= limit:
            break
        item = groups[tipe][0]
        slug = item.get("slug")
        if slug and slug not in used_slugs:
            selected.append(item)
            used_slugs.add(slug)

    if len(selected) < limit:
        for item in docs:
            if len(selected) >= limit:
                break
            slug = item.get("slug")
            if slug and slug not in used_slugs:
                selected.append(item)
                used_slugs.add(slug)

    return selected[:limit]


@app.get("/", response_class=HTMLResponse, tags=["Pages"])
async def index(request: Request):
    products_col = get_collection("products")
    properties_col = get_collection("properties")
    packages_col = get_collection("packages")
    categories_col = get_collection("master_categories")

    products = await products_col.find(
        {"is_popular": True, "is_published": {"$ne": False}}
    ).sort("updated_at", -1).to_list(length=6)
    popular_products = []
    for product in products:
        pricing = product.get("pricing") or {}
        popular_products.append({
            "name": product.get("name") or "Untitled Experience",
            "slug": product.get("slug"),
            "category_id": product.get("category_id") or "experience",
            "image": _home_image_url(
                product.get("cover_url")
                or ((product.get("transport") or {}).get("exterior_photo_url"))
            ),
            "currency": pricing.get("currency", "IDR"),
            "price": pricing.get("min_charge") or pricing.get("base_price"),
        })

    categories = await categories_col.find(
        {"is_popular": True, "is_active": {"$ne": False}}
    ).sort("label", 1).to_list(length=6)
    popular_categories = [
        {
            "id": category.get("id"),
            "label": category.get("label") or category.get("id"),
            "description": category.get("description") or "Curated Bali experiences selected by Bro Dewata.",
        }
        for category in categories
    ]
    product_query = {"is_published": {"$ne": False}}
    if not popular_products:
        fallback_products = await products_col.find(product_query).sort("updated_at", -1).to_list(length=6)
        for product in fallback_products:
            pricing = product.get("pricing") or {}
            popular_products.append({
                "name": product.get("name") or "Untitled Experience",
                "slug": product.get("slug"),
                "category_id": product.get("category_id") or "experience",
                "image": _home_image_url(product.get("cover_url") or ((product.get("transport") or {}).get("exterior_photo_url"))),
                "currency": pricing.get("currency", "IDR"),
                "price": _home_price(pricing),
            })

    if not popular_categories:
        fallback_categories = await categories_col.find({"is_active": {"$ne": False}}).sort("label", 1).to_list(length=8)
        popular_categories = [
            {
                "id": category.get("id"),
                "label": category.get("label") or category.get("id"),
                "description": category.get("description") or "Curated Bali experiences selected by Bro Dewata.",
            }
            for category in fallback_categories
        ]

    properties = await _diverse_popular_properties(limit=6)
    destination_cards = []
    for prop in properties:
        address = prop.get("alamat") or {}
        images = prop.get("images") or []
        location = ", ".join(part for part in [address.get("kabupaten"), address.get("provinsi")] if part) or "Bali"
        tipe_produk = prop.get("tipe_produk") or "destination"
        category_slug = tipe_produk.replace("_", "-")
        href = f"/destinations/{category_slug}"
        nama = prop.get("nama_tempat") or prop.get("slug") or "Untitled Destination"
        logger.info("[Home Destinations] %s tipe=%s href=%s", nama, tipe_produk, href)
        destination_cards.append({
            "name": nama,
            "slug": prop.get("slug"),
            "category": _home_label(prop.get("tipe_produk"), "Destination"),
            "location": location,
            "image": _home_image_url(images[0] if images else None),
            "href": href,
        })

    packages = await packages_col.find({"is_published": {"$ne": False}, "is_route_valid": True}).sort("updated_at", -1).to_list(length=4)
    package_cards = []
    for package in packages:
        preview = package.get("pricing_preview") or {}
        package_cards.append({
            "name": package.get("name") or "Curated Package",
            "slug": package.get("slug"),
            "category": _home_label(package.get("category_id"), "Package"),
            "location": _home_label(package.get("package_area"), "Bali"),
            "image": _home_image_url(package.get("cover_url")),
            "currency": preview.get("currency", "IDR"),
            "price": preview.get("estimated_total_for_2_adult") or preview.get("estimated_total_2_adults") or preview.get("unit_total"),
            "href": f"/products?category_id={package.get('category_id') or 'tour-package'}",
        })

    experience_cards = [
        {
            "name": product.get("name"),
            "slug": product.get("slug"),
            "category": _home_label(product.get("category_id")),
            "location": "Bali",
            "image": product.get("image"),
            "currency": product.get("currency") or "IDR",
            "price": product.get("price"),
            "href": f"/products/{product.get('slug')}",
        }
        for product in popular_products
    ]
    hero_image = next((card.get("image") for card in [*package_cards, *destination_cards, *experience_cards] if card.get("image")), None)
    home_context = {
        "request": request,
        "title": "Bro Dewata - Bali Experiences, Tours, Transport & Destinations",
        "description": "Discover Bali experiences, private transport, destinations, and curated travel packages with Bro Dewata.",
        "categories": popular_categories,
        "experiences": experience_cards,
        "destinations": destination_cards,
        "packages": package_cards,
        "hero_image": hero_image,
        "stats": {
            "experiences": await products_col.count_documents(product_query),
            "destinations": await properties_col.count_documents({"is_published": {"$ne": False}}),
            "packages": await packages_col.count_documents({"is_published": {"$ne": False}, "is_route_valid": True}),
        },
    }
    return templates.TemplateResponse("public/home.html", home_context)
