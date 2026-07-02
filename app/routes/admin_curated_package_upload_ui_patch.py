from __future__ import annotations

import json

from fastapi import Depends, Request
from fastapi.responses import HTMLResponse

from app.core.auth import require_admin
from app.routes import admin_packages
from app.routes.admin_curated_package_patch import (
    DURATION_TYPE_OPTIONS,
    PRICE_UNITS,
    THEME_OPTIONS,
    WEEKDAYS,
    _get_package,
    templates,
)


async def curated_package_editor_with_upload(slug: str, request: Request, admin: dict = Depends(require_admin)):
    package = await _get_package(slug)
    return templates.TemplateResponse(
        "admin/packages/curated_editor_upload.html",
        {
            "request": request,
            "title": f"Edit Package - {package.get('name')}",
            "admin": admin,
            "package": package,
            "package_json": json.dumps(package, ensure_ascii=False, default=str),
            "theme_options": THEME_OPTIONS,
            "duration_type_options": DURATION_TYPE_OPTIONS,
            "price_units": PRICE_UNITS,
            "weekdays": WEEKDAYS,
        },
    )


admin_packages.router.add_api_route(
    "/admin/packages/{slug}/edit",
    curated_package_editor_with_upload,
    methods=["GET"],
    response_class=HTMLResponse,
)

routes = list(admin_packages.router.routes)
new_routes = [route for route in routes if getattr(getattr(route, "endpoint", None), "__name__", "") == "curated_package_editor_with_upload"]
old_routes = [route for route in routes if route not in new_routes]
admin_packages.router.routes = new_routes + old_routes
