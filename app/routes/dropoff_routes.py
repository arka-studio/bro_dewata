from fastapi import Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app.core.config import settings
from app.routes import admin_products

router = admin_products.router
templates = Jinja2Templates(directory="app/templates")
templates.env.globals["BASE_URL"] = settings.BASE_URL


@router.get("/transportation/private-drop-off", response_class=HTMLResponse, tags=["Transportation"])
async def dropoff_page(request: Request):
    return templates.TemplateResponse(
        "public/private_drop_off.html",
        {
            "request": request,
            "title": "Private Drop Off Across Bali | Bro Dewata",
            "description": "Book private point to point transport across Bali with flexible pickup and local driver support.",
            "google_maps_api_key": settings.GOOGLE_MAPS_API_KEY,
        },
    )
