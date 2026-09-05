from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app.core.config import settings
from app.core.database import get_collection

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")
templates.env.globals["BASE_URL"] = settings.BASE_URL

COLLECTION_NAME = "airport_transfer_destinations"


@router.get("/{slug}", response_class=HTMLResponse, tags=["Transportation"])
async def airport_transfer_destination(request: Request, slug: str):
    destination = await get_collection(COLLECTION_NAME).find_one(
        {"slug": slug, "status": "published"}
    )

    if not destination:
        return templates.TemplateResponse(
            "public/404.html",
            {
                "request": request,
                "title": "Airport transfer destination not found",
                "message": "We couldn’t find this airport transfer destination.",
            },
            status_code=404,
        )

    seo = destination.get("seo") or {}
    name = str(destination.get("name") or slug.replace("-", " ").title())
    title = str(seo.get("title") or f"{name} | Bro Dewata")
    description = str(seo.get("meta_description") or seo.get("intro") or f"Book a private Bali airport transfer to {name}.")

    context = {
        "request": request,
        "destination": destination,
        "title": title,
        "description": description,
    }
    return templates.TemplateResponse("public/airport_transfer_destination.html", context)
