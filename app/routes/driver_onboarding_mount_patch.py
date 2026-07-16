from __future__ import annotations

from app.routes import admin_drivers, driver_api
from app.routes.admin_driver_onboarding_api import router as admin_driver_onboarding_router
from app.routes.driver_onboarding_api import router as driver_onboarding_router


if not getattr(driver_api.router, "brod_driver_onboarding_router_mounted", False):
    driver_api.router.include_router(driver_onboarding_router)
    driver_api.router.brod_driver_onboarding_router_mounted = True

if not getattr(admin_drivers.router, "brod_admin_driver_onboarding_router_mounted", False):
    admin_drivers.router.include_router(admin_driver_onboarding_router)
    admin_drivers.router.brod_admin_driver_onboarding_router_mounted = True
