from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app.core.database import get_collection
from app.core.security import hash_password

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")


def clean(value: Any) -> str:
    return str(value or "").strip()


def as_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except Exception:
        return default


def page(request: Request, error: str | None = None, form: dict | None = None):
    return templates.TemplateResponse(
        "public/driver_register.html",
        {"request": request, "error": error, "form": form or {}},
    )


@router.get("/driver/register", response_class=HTMLResponse)
async def driver_register_page(request: Request):
    return page(request)


@router.get("/driver/register/success", response_class=HTMLResponse)
async def driver_register_success(request: Request):
    return templates.TemplateResponse("public/driver_register_success.html", {"request": request})


@router.post("/driver/register", response_class=HTMLResponse)
async def driver_register_submit(
    request: Request,
    name: str = Form(...),
    phone: str = Form(...),
    email: str = Form(""),
    password: str = Form(...),
    address: str = Form(""),
    emergency_contact: str = Form(""),
    vehicle_type: str = Form("MPV"),
    brand: str = Form(""),
    model: str = Form(""),
    color: str = Form(""),
    year: str = Form(""),
    plate_number: str = Form(...),
    max_pax: str = Form("4"),
    max_luggage: str = Form("2"),
    bank_name: str = Form(""),
    bank_account_name: str = Form(""),
    bank_account_number: str = Form(""),
    website: str = Form(""),
):
    form = {
        "name": clean(name),
        "phone": clean(phone),
        "email": clean(email).lower(),
        "address": clean(address),
        "emergency_contact": clean(emergency_contact),
        "vehicle_type": clean(vehicle_type) or "MPV",
        "brand": clean(brand),
        "model": clean(model),
        "color": clean(color),
        "year": clean(year),
        "plate_number": clean(plate_number).upper(),
        "max_pax": clean(max_pax) or "4",
        "max_luggage": clean(max_luggage) or "2",
        "bank_name": clean(bank_name),
        "bank_account_name": clean(bank_account_name),
        "bank_account_number": clean(bank_account_number),
    }
    if clean(website):
        return RedirectResponse(url="/driver/register/success", status_code=303)
    if not form["name"] or not form["phone"] or not password or not form["plate_number"]:
        return page(request, "Please fill name, WhatsApp, password, and plate number.", form)
    if len(password) < 6:
        return page(request, "Password must be at least 6 characters.", form)

    col = get_collection("driver_users")
    if await col.find_one({"phone": form["phone"]}):
        return page(request, "This WhatsApp number is already registered. Please contact Bro Dewata admin.", form)
    if form["email"] and await col.find_one({"email": form["email"]}):
        return page(request, "This email is already registered. Please contact Bro Dewata admin.", form)

    now = datetime.now(timezone.utc)
    driver = {
        "name": form["name"],
        "email": form["email"] or None,
        "phone": form["phone"],
        "hashed_password": hash_password(password),
        "address": form["address"],
        "emergency_contact": form["emergency_contact"],
        "role": "driver",
        "status": "pending",
        "verification_status": "pending",
        "is_active": False,
        "is_online": False,
        "rating": 5.0,
        "bank_account": {
            "bank_name": form["bank_name"],
            "account_name": form["bank_account_name"],
            "account_number": form["bank_account_number"],
        },
        "vehicle": {
            "type": form["vehicle_type"],
            "brand": form["brand"],
            "model": form["model"],
            "color": form["color"],
            "year": as_int(form["year"]),
            "plate_number": form["plate_number"],
            "tier_id": "",
            "max_pax": as_int(form["max_pax"], 4),
            "max_luggage": as_int(form["max_luggage"], 2),
            "services": {"airport_transfer": False, "private_drop_off": False},
            "status": "pending",
        },
        "created_at": now,
        "updated_at": now,
    }
    await col.insert_one(driver)
    return RedirectResponse(url="/driver/register/success", status_code=303)
