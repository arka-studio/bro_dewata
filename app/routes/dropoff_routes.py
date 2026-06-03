from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates

from app.core.config import settings
from app.routes import admin_products
from app.services.private_drop_off_search import PrivateDropOffSearchService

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


@router.get("/transportation/private-drop-off/result", response_class=HTMLResponse, tags=["Transportation"])
async def dropoff_result_page(request: Request):
    return templates.TemplateResponse(
        "public/private_drop_off_result.html",
        {
            "request": request,
            "title": "Private Drop Off Options | Bro Dewata",
            "description": "Review your private drop off route, vehicle options, and estimated price.",
            "google_maps_api_key": settings.GOOGLE_MAPS_API_KEY,
        },
    )


@router.post("/api/private-drop-off/search", tags=["Transportation"])
async def private_dropoff_search(request: Request):
    try:
        payload = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid search payload") from exc

    required = ["pickup_place_id", "pickup_name", "destination_place_id", "destination_name", "date", "time"]
    for key in required:
        if not payload.get(key):
            raise HTTPException(status_code=422, detail=f"{key} is required")

    result = await PrivateDropOffSearchService.perform_search(
        pickup_place_id=payload["pickup_place_id"],
        pickup_name=payload["pickup_name"],
        destination_place_id=payload["destination_place_id"],
        destination_name=payload["destination_name"],
        date=payload["date"],
        time=payload["time"],
        adults=int(payload.get("adults") or 1),
        luggage=int(payload.get("luggage") or 0),
    )
    return JSONResponse(result)
