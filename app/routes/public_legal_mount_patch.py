"""Mount public legal routes without expanding the already-large main.py module."""

from app.routes import admin_packages
from app.routes.public_legal import router as public_legal_router


if not getattr(admin_packages.router, "brod_public_legal_routes_mounted", False):
    admin_packages.router.include_router(public_legal_router, tags=["Public Legal"])
    admin_packages.router.brod_public_legal_routes_mounted = True
