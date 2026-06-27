from __future__ import annotations

from fastapi import Depends, HTTPException, Request
from fastapi.responses import HTMLResponse

from app.core.auth import require_admin
from app.core.database import get_collection
from app.routes import admin_vendor_products


async def product_create_page_basic(request: Request, admin: dict = Depends(require_admin)):
    return admin_vendor_products.templates.TemplateResponse(
        "admin/vendor_products/form_basic.html",
        admin_vendor_products.ctx(
            request,
            admin,
            title="Add Vendor Product",
            mode="create",
            product={},
            vendors=await admin_vendor_products.load_vendors(),
            error=None,
        ),
    )


async def product_edit_page_basic(request: Request, slug: str, admin: dict = Depends(require_admin)):
    vendors = await admin_vendor_products.load_vendors()
    doc = await get_collection("products").find_one({"slug": slug})
    if not doc:
        raise HTTPException(status_code=404, detail="Product not found")
    return admin_vendor_products.templates.TemplateResponse(
        "admin/vendor_products/form_basic.html",
        admin_vendor_products.ctx(
            request,
            admin,
            title=f"Edit {doc.get('name')}",
            mode="edit",
            product=admin_vendor_products.prepare_product(doc, admin_vendor_products.vendor_map(vendors)),
            vendors=vendors,
            error=None,
        ),
    )


admin_vendor_products.router.add_api_route(
    "/admin/products/create",
    product_create_page_basic,
    methods=["GET"],
    response_class=HTMLResponse,
)
admin_vendor_products.router.add_api_route(
    "/admin/products/{slug}/edit",
    product_edit_page_basic,
    methods=["GET"],
    response_class=HTMLResponse,
)

routes = list(admin_vendor_products.router.routes)
new_routes = [route for route in routes if getattr(getattr(route, "endpoint", None), "__name__", "") in {"product_create_page_basic", "product_edit_page_basic"}]
old_routes = [route for route in routes if route not in new_routes]
admin_vendor_products.router.routes = new_routes + old_routes
