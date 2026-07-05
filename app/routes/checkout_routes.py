from __future__ import annotations

from fastapi import Request
from fastapi.responses import JSONResponse

from app.routes import admin_products

router = admin_products.router


@router.post("/api/bookings/{booking_id}/checkout", tags=["Payments"])
async def booking_checkout(booking_id: str, request: Request):
    return JSONResponse({"ok": False, "detail": "Route is not wired yet"}, status_code=501)
