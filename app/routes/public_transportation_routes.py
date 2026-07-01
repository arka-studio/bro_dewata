from __future__ import annotations

from fastapi import Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app.core.config import settings
from app.routes import admin_products

router = admin_products.router

templates = Jinja2Templates(directory="app/templates")
templates.env.globals["BASE_URL"] = settings.BASE_URL


@router.get("/transportation", response_class=HTMLResponse, tags=["Transportation"])
async def transportation_page(request: Request):
    return templates.TemplateResponse(
        "public/transportation.html",
        {
            "request": request,
            "title": "Bali Transportation, Car Rental & Transfer | Bro Dewata",
            "description": "Explore Bro Dewata transportation services in Bali, including airport transfer, private drop-off, and rental options.",
        },
    )
