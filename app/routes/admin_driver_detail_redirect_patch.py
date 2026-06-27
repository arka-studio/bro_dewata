from __future__ import annotations

from fastapi.responses import RedirectResponse

from app.routes import admin as admin_routes
from app.routes import admin_products
from app.routes import driver_public_registration


admin_products.router.include_router(driver_public_registration.router)


async def driver_detail_redirect(driver_id: str):
    return RedirectResponse(url=f"/admin/drivers/{driver_id}/edit", status_code=303)


admin_routes.router.add_api_route(
    "/drivers/{driver_id}",
    driver_detail_redirect,
    methods=["GET"],
)

routes = list(admin_routes.router.routes)


def priority(route):
    path = getattr(route, "path", "")
    methods = getattr(route, "methods", set()) or set()
    endpoint_name = getattr(getattr(route, "endpoint", None), "__name__", "")
    if path == "/drivers/create" and "GET" in methods:
        return 0
    if path == "/drivers/create" and "POST" in methods:
        return 1
    if path == "/drivers" and "GET" in methods:
        return 2
    if path == "/drivers/{driver_id}/edit":
        return 3
    if path == "/drivers/{driver_id}/status":
        return 4
    if endpoint_name == "driver_detail_redirect":
        return 5
    return 10


admin_routes.router.routes = sorted(routes, key=priority)
