from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app.core.auth import require_admin
from app.services.payment_method_config_service import (
    SUPPORTED_GATEWAYS,
    get_all_payment_methods,
    route_all_payment_methods_to_doku,
    seed_default_payment_methods,
    toggle_payment_method,
    update_payment_method_config,
)

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")


def _clean_csv(value: str | None) -> list[str]:
    return [item.strip() for item in str(value or "").split(",") if item.strip()]


@router.get("/admin/payment-methods", response_class=HTMLResponse)
async def payment_methods_list(request: Request, admin: dict = Depends(require_admin)):
    methods = await get_all_payment_methods()
    stats = {
        "total": len(methods),
        "enabled": sum(1 for method in methods if method.get("is_enabled")),
        "midtrans": sum(1 for method in methods if method.get("gateway") == "midtrans"),
        "xendit": sum(1 for method in methods if method.get("gateway") == "xendit"),
        "doku": sum(1 for method in methods if method.get("gateway") == "doku"),
    }
    return templates.TemplateResponse(
        "admin/payment_methods/list.html",
        {
            "request": request,
            "admin": admin,
            "title": "Payment Settings — Bro Dewata Admin",
            "methods": methods,
            "stats": stats,
            "supported_gateways": sorted(SUPPORTED_GATEWAYS),
            "now": datetime.utcnow(),
        },
    )


@router.post("/admin/payment-methods/seed", response_class=HTMLResponse)
async def payment_methods_seed(admin: dict = Depends(require_admin)):
    await seed_default_payment_methods()
    return RedirectResponse(url="/admin/payment-methods?seeded=1", status_code=303)


@router.post("/admin/payment-methods/route-doku", response_class=HTMLResponse)
async def payment_methods_route_doku(admin: dict = Depends(require_admin)):
    changed = await route_all_payment_methods_to_doku()
    return RedirectResponse(url=f"/admin/payment-methods?routed_doku={changed}", status_code=303)


@router.post("/admin/payment-methods/{method_id}/toggle", response_class=HTMLResponse)
async def payment_method_toggle(method_id: str, admin: dict = Depends(require_admin)):
    method = await toggle_payment_method(method_id)
    if not method:
        raise HTTPException(status_code=404, detail="Payment method not found")
    return RedirectResponse(url="/admin/payment-methods?toggled=1", status_code=303)


@router.post("/admin/payment-methods/{method_id}", response_class=HTMLResponse)
async def payment_method_update(
    method_id: str,
    label: str = Form(...),
    category: str = Form(""),
    description: str = Form(""),
    gateway: str = Form("midtrans"),
    priority: int = Form(999),
    enabled_payments: str = Form(""),
    xendit_channel_code: str = Form(""),
    doku_integration_mode: str = Form(""),
    doku_channel: str = Form(""),
    doku_partner_service_id: str = Form(""),
    doku_customer_no_prefix: str = Form(""),
    is_enabled: str | None = Form(None),
    admin: dict = Depends(require_admin),
):
    method = await update_payment_method_config(
        method_id,
        {
            "label": label,
            "category": category,
            "description": description,
            "gateway": gateway,
            "priority": priority,
            "enabled_payments": _clean_csv(enabled_payments),
            "xendit_channel_code": xendit_channel_code,
            "doku_integration_mode": doku_integration_mode,
            "doku_channel": doku_channel,
            "doku_partner_service_id": doku_partner_service_id,
            "doku_customer_no_prefix": doku_customer_no_prefix,
            "is_enabled": is_enabled == "on",
        },
    )
    if not method:
        raise HTTPException(status_code=404, detail="Payment method not found")
    return RedirectResponse(url=f"/admin/payment-methods?updated={method_id}", status_code=303)
