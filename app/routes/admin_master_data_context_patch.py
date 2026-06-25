"""AdminLTE master-data page overrides.

The master-data list templates now extend the AdminLTE admin base layout, which
expects an `admin` context object. The legacy master_data routes did not pass
that context, causing `admin is undefined` on categories, regions, and tiers.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse

from app.core.auth import require_admin
from app.core.database import get_collection
from app.routes import master_data

router = APIRouter()


@router.get("/categories", response_class=HTMLResponse, summary="AdminLTE: List activity categories")
async def list_categories_adminlte(
    request: Request,
    popular: str = Query("all"),
    admin: dict = Depends(require_admin),
):
    await master_data._seed_if_empty("master_categories", master_data._DEFAULT_CATEGORIES)
    col = get_collection("master_categories")
    query = {}
    if popular == "popular":
        query["is_popular"] = True
    elif popular == "not_popular":
        query["is_popular"] = {"$ne": True}
    elif popular != "all":
        popular = "all"

    docs = await col.find(query).to_list(length=200)
    categories = []
    for doc in docs:
        doc["is_popular"] = doc.get("is_popular") is True
        categories.append(master_data._strip_mongo_id(doc))

    return master_data.templates.TemplateResponse(
        "admin/master_data/categories.html",
        {
            "request": request,
            "admin": admin,
            "categories": categories,
            "current_popular": popular,
            "title": "Manage Categories — Bro Dewata",
        },
    )


@router.get("/regions", response_class=HTMLResponse, summary="AdminLTE: List Bali regions")
async def list_regions_adminlte(request: Request, admin: dict = Depends(require_admin)):
    await master_data._seed_if_empty("master_regions", master_data._DEFAULT_REGIONS)
    col = get_collection("master_regions")
    docs = await col.find().to_list(length=200)
    regions = [master_data._strip_mongo_id(doc) for doc in docs]

    return master_data.templates.TemplateResponse(
        "admin/master_data/regions.html",
        {
            "request": request,
            "admin": admin,
            "regions": regions,
            "title": "Manage Regions — Bro Dewata",
        },
    )


@router.get("/tiers", response_class=HTMLResponse, summary="AdminLTE: List service tiers")
async def list_tiers_adminlte(request: Request, admin: dict = Depends(require_admin)):
    await master_data._seed_if_empty("master_tiers", master_data._DEFAULT_TIERS)
    col = get_collection("master_tiers")
    docs = await col.find().to_list(length=200)
    tiers = [master_data._strip_mongo_id(doc) for doc in docs]

    return master_data.templates.TemplateResponse(
        "admin/master_data/tiers.html",
        {
            "request": request,
            "admin": admin,
            "tiers": tiers,
            "title": "Manage Service Tiers — Bro Dewata",
        },
    )


def _prepend_master_data_adminlte_routes() -> None:
    existing_count = len(master_data.router.routes)
    for route in router.routes:
        master_data.router.routes.append(route)
    new_routes = master_data.router.routes[existing_count:]
    old_routes = master_data.router.routes[:existing_count]
    master_data.router.routes = [*new_routes, *old_routes]


_prepend_master_data_adminlte_routes()
