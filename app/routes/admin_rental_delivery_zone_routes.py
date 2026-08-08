from __future__ import annotations

from typing import Any
from fastapi import Depends, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app.core.auth import require_admin
from app.routes import admin_products
from app.services.rental_delivery_zone_service import (
    create_delivery_zone,
    delete_delivery_zone,
    list_delivery_zones,
    match_delivery_zone,
    seed_default_delivery_zones,
    toggle_delivery_zone_status,
    update_delivery_zone,
)

router = admin_products.router
templates = Jinja2Templates(directory="app/templates")


@router.get("/admin/rental/zones", response_class=HTMLResponse)
async def admin_rental_zones_page(request: Request, admin: dict = Depends(require_admin)):
    zones = await list_delivery_zones(active_only=False)
    active_count = sum(1 for z in zones if z.get("is_active"))
    return templates.TemplateResponse(
        "admin/rental/delivery_zones.html",
        {
            "request": request,
            "admin": admin,
            "zones": zones,
            "active_count": active_count,
            "total_count": len(zones),
            "current_path": request.url.path,
        },
    )


@router.post("/admin/rental/zones/create", response_class=HTMLResponse, dependencies=[Depends(require_admin)])
async def admin_rental_zones_create(
    request: Request,
    name: str = Form(...),
    zone_code: str = Form(""),
    coverage_areas: str = Form(...),
    delivery_fee: float = Form(0.0),
    minimum_rental_days: int = Form(1),
    is_active: bool = Form(True),
):
    await create_delivery_zone(
        {
            "name": name,
            "zone_code": zone_code,
            "coverage_areas": coverage_areas,
            "delivery_fee": delivery_fee,
            "minimum_rental_days": minimum_rental_days,
            "is_active": is_active,
        }
    )
    return RedirectResponse(url="/admin/rental/zones?created=1", status_code=303)


@router.post("/admin/rental/zones/{zone_id}/edit", response_class=HTMLResponse, dependencies=[Depends(require_admin)])
async def admin_rental_zones_edit(
    request: Request,
    zone_id: str,
    name: str = Form(...),
    coverage_areas: str = Form(...),
    delivery_fee: float = Form(0.0),
    minimum_rental_days: int = Form(1),
    is_active: bool = Form(False),
):
    await update_delivery_zone(
        zone_id,
        {
            "name": name,
            "coverage_areas": coverage_areas,
            "delivery_fee": delivery_fee,
            "minimum_rental_days": minimum_rental_days,
            "is_active": is_active,
        },
    )
    return RedirectResponse(url="/admin/rental/zones?updated=1", status_code=303)


@router.post("/admin/rental/zones/{zone_id}/toggle", response_class=HTMLResponse, dependencies=[Depends(require_admin)])
async def admin_rental_zones_toggle(request: Request, zone_id: str):
    await toggle_delivery_zone_status(zone_id)
    return RedirectResponse(url="/admin/rental/zones?toggled=1", status_code=303)


@router.post("/admin/rental/zones/{zone_id}/delete", response_class=HTMLResponse, dependencies=[Depends(require_admin)])
async def admin_rental_zones_delete(request: Request, zone_id: str):
    await delete_delivery_zone(zone_id)
    return RedirectResponse(url="/admin/rental/zones?deleted=1", status_code=303)


@router.post("/admin/rental/zones/seed", response_class=HTMLResponse, dependencies=[Depends(require_admin)])
async def admin_rental_zones_seed(request: Request):
    await seed_default_delivery_zones(force=True)
    return RedirectResponse(url="/admin/rental/zones?reseeded=1", status_code=303)


# Public API Endpoints
@router.get("/api/rental/delivery-zones", tags=["Transportation"])
async def public_rental_delivery_zones_api():
    zones = await list_delivery_zones(active_only=True)
    return JSONResponse({"ok": True, "zones": zones})


@router.get("/api/rental/calculate-delivery-fee", tags=["Transportation"])
async def public_rental_calculate_delivery_fee_api(pickup_location: str = "", return_location: str = ""):
    pickup_match = await match_delivery_zone(pickup_location)
    return_match = await match_delivery_zone(return_location) if return_location else pickup_match

    # Choose higher fee & higher min_days if pickup and return differ
    fee = max(pickup_match["delivery_fee"], return_match["delivery_fee"])
    min_days = max(pickup_match["minimum_rental_days"], return_match["minimum_rental_days"])
    fee_idr = int(round(fee * 16000)) if fee > 0 else 0
    fee_text = f"IDR {fee_idr:,} (${fee:.0f})" if fee > 0 else "FREE ($0)"

    return JSONResponse(
        {
            "ok": True,
            "pickup_zone": pickup_match["zone"],
            "return_zone": return_match["zone"],
            "delivery_fee": fee,
            "delivery_fee_idr": fee_idr,
            "delivery_fee_text": fee_text,
            "minimum_rental_days": min_days,
            "pickup_matched": pickup_match["matched"],
            "return_matched": return_match["matched"],
        }
    )
