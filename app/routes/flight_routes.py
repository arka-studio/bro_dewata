from __future__ import annotations

import logging
from fastapi import Query
from fastapi.responses import JSONResponse

from app.routes import admin_products
from app.services.aviationstack_service import lookup_flight

logger = logging.getLogger(__name__)
router = admin_products.router


@router.get("/api/flights/verify", tags=["Flights"])
async def verify_flight(
    flight_number: str = Query(..., description="Flight number e.g. GA402 or SQ938"),
    date: str | None = Query(None, description="Flight date in YYYY-MM-DD format"),
) -> JSONResponse:
    print(f"\n[DEBUG FLIGHT ROUTE] Received request: flight_number='{flight_number}', date='{date}'", flush=True)
    logger.info("[DEBUG FLIGHT ROUTE] Received request: flight_number='%s', date='%s'", flight_number, date)
    result = await lookup_flight(flight_number=flight_number, date_str=date)
    print(f"[DEBUG FLIGHT ROUTE] Returning result: {result}\n", flush=True)
    return JSONResponse(result)
