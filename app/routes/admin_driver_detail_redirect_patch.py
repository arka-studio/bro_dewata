from __future__ import annotations

from fastapi.responses import RedirectResponse

from app.routes import admin as admin_routes


async def driver_detail_redirect(driver_id: str):
    return RedirectResponse(url=f"/admin/drivers/{driver_id}/edit", status_code=303)


admin_routes.router.add_api_route(
    "/drivers/{driver_id}",
    driver_detail_redirect,
    methods=["GET"],
)

routes = list(admin_routes.router.routes)
new_routes = [route for route in routes if getattr(getattr(route, "endpoint", None), "__name__", "") == "driver_detail_redirect"]
old_routes = [route for route in routes if route not in new_routes]
admin_routes.router.routes = new_routes + old_routes
