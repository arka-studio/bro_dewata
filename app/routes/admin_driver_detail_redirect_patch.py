from __future__ import annotations

from fastapi.responses import RedirectResponse

from app.routes import admin as admin_routes


async def driver_detail_redirect(driver_id: str):
    return RedirectResponse(url=f"/admin/drivers/{driver_id}/edit", status_code=303)


for route in admin_routes.router.routes:
    path = getattr(route, "path", "")
    methods = getattr(route, "methods", set()) or set()
    if path == "/drivers/{driver_id}" and "GET" in methods:
        route.endpoint = driver_detail_redirect
