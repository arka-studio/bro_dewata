from __future__ import annotations

import logging
from typing import Any
from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse

from app.services.geo_currency_service import (
    COUNTRY_TO_CURRENCY,
    DEFAULT_RATES_FROM_IDR,
    SUPPORTED_CURRENCIES,
    country_to_currency,
    get_exchange_rates,
)

logger = logging.getLogger(__name__)

router = APIRouter()


def detect_visitor_country(request: Request) -> str | None:
    # 1. Cloudflare IP country header
    cf_country = request.headers.get("cf-ipcountry")
    if cf_country and len(cf_country) == 2 and cf_country.upper() != "XX":
        return cf_country.upper()

    # 2. X-Country-Code header
    x_country = request.headers.get("x-country-code")
    if x_country and len(x_country) == 2:
        return x_country.upper()

    return None


def get_visitor_currency(request: Request) -> str:
    # 1. Cookie override
    cookie_curr = request.cookies.get("visitor_currency")
    if cookie_curr:
        c = cookie_curr.strip().upper()
        if any(item["code"] == c for item in SUPPORTED_CURRENCIES):
            return c

    # 2. Header detection
    country = detect_visitor_country(request)
    if country:
        return country_to_currency(country)

    return "IDR"


@router.get("/api/currency/info", tags=["Currency"])
async def get_currency_info(request: Request) -> JSONResponse:
    country = detect_visitor_country(request) or "ID"
    currency = get_visitor_currency(request)
    rates = await get_exchange_rates()
    return JSONResponse(
        {
            "ok": True,
            "detected_country": country,
            "currency": currency,
            "supported_currencies": SUPPORTED_CURRENCIES,
            "rates_from_idr": rates,
        }
    )


@router.post("/api/currency/set", tags=["Currency"])
async def set_visitor_currency(request: Request, response: Response) -> JSONResponse:
    try:
        data = await request.json()
    except Exception:
        data = {}

    currency = str(data.get("currency") or "IDR").strip().upper()
    valid_codes = [item["code"] for item in SUPPORTED_CURRENCIES]
    if currency not in valid_codes:
        currency = "IDR"

    res = JSONResponse({"ok": True, "currency": currency})
    res.set_cookie(
        key="visitor_currency",
        value=currency,
        max_age=30 * 24 * 3600,  # 30 days
        path="/",
        samesite="lax",
    )
    return res
