"""
Bro Dewata – Boutique Tourism Marketplace
Main application entry point.
"""

import html
import json
import logging
import mimetypes
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from urllib.parse import quote

from fastapi import FastAPI, Depends, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response, FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.core.database import connect_to_mongo, close_mongo_connection, get_collection
from app.routes import vendors, master_data, product_factory, admin, vendor_portal, admin_experiences, admin_products, admin_packages, flight_routes
from app.routes import public_airport_transfer_destinations
from app.services.customer_profile_service import (
    customer_prefill,
    load_customer_profile,
    normalize_whatsapp,
    update_customer_profile,
)

logger = logging.getLogger(__name__)
from app.core.auth import require_admin, RedirectException


# ---------------------------------------------------------------------------
# Lifespan: DB connect / disconnect
# ---------------------------------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage startup and shutdown events."""
    await connect_to_mongo()
    from app.services.geo_currency_service import get_exchange_rates
    try:
        await get_exchange_rates()
    except Exception as exc:
        logger.warning("[Main] Initial exchange rate fetch failed: %s", exc)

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
mimetypes.add_type("image/webp", ".webp")
app.mount("/static", StaticFiles(directory="static"), name="static")

# Jinja2 templates
templates = Jinja2Templates(directory="app/templates")
templates.env.globals["BASE_URL"] = settings.BASE_URL

from fastapi.exceptions import RequestValidationError

@app.exception_handler(RedirectException)
async def redirect_exception_handler(request: Request, exc: RedirectException):
    return RedirectResponse(url=exc.url)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    if request.url.path.startswith("/admin"):
        return RedirectResponse(
            url="/admin/login?error=Please+enter+both+email+and+password",
            status_code=302,
        )
    return JSONResponse(
        status_code=422,
        content={"detail": exc.errors()},
    )


# ---------------------------------------------------------------------------
# Customer account profile + global booking prefill
# ---------------------------------------------------------------------------


def _account_e(value) -> str:
    return html.escape(str(value or ""))


def _account_initials(value: str) -> str:
    parts = [part for part in str(value or "").replace("@", " ").replace(".", " ").split() if part]
    if not parts:
        return "BD"
    return "".join(part[0] for part in parts[:2]).upper()


def _account_date(value, *, with_time: bool = False) -> str:
    if not value:
        return "-"
    dt = value
    if not isinstance(dt, datetime):
        try:
            dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except Exception:
            return str(value)
    fmt = "%d %b %Y, %H:%M" if with_time else "%d %b %Y"
    return dt.strftime(fmt)


def _account_provider(profile: dict, customer_user: dict) -> str:
    provider = str(profile.get("provider") or customer_user.get("provider") or "").lower()
    identities = profile.get("provider_identities") or {}
    haystack = f"{provider} {' '.join(str(key).lower() for key in identities.keys())}"
    if "google" in haystack:
        return "Google"
    if "apple" in haystack:
        return "Apple"
    if "password" in haystack or "firebase" in haystack or provider:
        return "Email / Firebase"
    return "Email / Firebase"


async def _inject_customer_prefill(response, request: Request, customer_user: dict | None):
    return response


# ---------------------------------------------------------------------------
# Routers
# ---------------------------------------------------------------------------

from app.core.auth import require_admin

from app.routes import vendors, master_data, product_factory, admin, vendor_portal, admin_experiences, admin_products, admin_packages, admin_rental, admin_rental_delete_patch, admin_rental_delivery_zone_routes, public_transportation_routes, public_airport_transfer_routes, airport_transfer_result_whatsapp_patch, public_destinations, driver_api, admin_drivers, geo_currency_routes  # noqa: F401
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
app.include_router(public_airport_transfer_destinations.router, tags=["Airport Transfer Destinations"])
app.include_router(driver_api.router, prefix="/api/driver", tags=["Driver API"])
app.include_router(admin_drivers.router, prefix="/api/admin", tags=["Admin Drivers"])
app.include_router(geo_currency_routes.router, tags=["Currency"])


@app.get("/robots.txt", include_in_schema=False)
async def robots_txt():
    base_url = settings.BASE_URL.rstrip("/")
    content = f"User-agent: *\nAllow: /\n\nSitemap: {base_url}/sitemap.xml\n"
    return Response(content=content, media_type="text/plain")


@app.get("/sitemap.xml", include_in_schema=False)
async def sitemap_xml():
    base_url = settings.BASE_URL.rstrip("/")
    areas = await get_collection("destination_areas").find(
        {"is_published": True, "is_archived": {"$ne": True}},
        {"slug": 1},
    ).sort([("display_order", 1), ("name", 1)]).to_list(length=1000)
    properties = await get_collection("properties").find(
        {"is_published": {"$ne": False}, "hidden": {"$ne": True}},
        {"slug": 1, "tipe_produk": 1},
    ).to_list(length=5000)
    packages = await get_collection("packages").find(
        {"is_published": True},
        {"slug": 1},
    ).to_list(length=1000)
    rental_products = await get_collection("products").find(
        {
            "category_id": "transport",
            "service_types": "rental",
            "is_published": {"$ne": False},
        },
        {"slug": 1},
    ).to_list(length=100)

    urls = [
        f"{base_url}/",
        f"{base_url}/destinations/",
        f"{base_url}/packages",
        f"{base_url}/packages/custom",
        f"{base_url}/transportation",
        f"{base_url}/transportation/airport-transfer",
        f"{base_url}/transportation/private-drop-off",
        f"{base_url}/explore-experience",
        f"{base_url}/why-choose-bro-dewata",
        f"{base_url}/terms-and-conditions",
    ]
    urls.extend(
        f"{base_url}/destinations/areas/{quote(str(area.get('slug')).strip(), safe='-')}"
        for area in areas
        if str(area.get("slug") or "").strip()
    )
    category_slugs = {
        str(prop.get("tipe_produk") or "").strip().replace("_", "-")
        for prop in properties
        if str(prop.get("tipe_produk") or "").strip()
    }
    urls.extend(f"{base_url}/destinations/{slug}" for slug in sorted(category_slugs))
    urls.extend(
        f"{base_url}/destinations/{str(prop.get('tipe_produk') or 'destination').strip().replace('_', '-')}/{quote(str(prop.get('slug')).strip(), safe='-')}"
        for prop in properties
        if str(prop.get("slug") or "").strip()
    )
    urls.extend(
        f"{base_url}/packages/{quote(str(package.get('slug')).strip(), safe='-')}"
        for package in packages
        if str(package.get("slug") or "").strip()
    )
    urls.extend(
        f"{base_url}/transportation/rental/{quote(str(product.get('slug')).strip(), safe='-')}"
        for product in rental_products
        if str(product.get("slug") or "").strip()
    )
    airport_destinations = await get_collection("airport_transfer_destinations").find(
        {"status": "published"},
        {"slug": 1},
    ).sort([("sort_order", 1), ("name", 1)]).to_list(length=1000)
    urls.extend(
        f"{base_url}/transportation/airport-transfer/{quote(str(destination.get('slug')).strip(), safe='-')}"
        for destination in airport_destinations
        if str(destination.get("slug") or "").strip()
    )
    urlset = "\n".join(
        f"  <url><loc>{html.escape(url)}</loc></url>" for url in urls
    )
    content = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"{urlset}\n"
        "</urlset>\n"
    )
    return Response(content=content, media_type="application/xml")


# ---------------------------------------------------------------------------
# Health-check
# ---------------------------------------------------------------------------

@app.get("/health", tags=["Health"])
async def health_check():
    """Simple liveness probe."""
    return {"status": "ok", "service": "bro-dewata"}


# Existing root/home implementation continues below in the canonical source.
