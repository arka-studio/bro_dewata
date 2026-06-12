"""
Bro Dewata – Boutique Tourism Marketplace
Main application entry point.
"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.core.database import connect_to_mongo, close_mongo_connection, get_collection
from app.routes import vendors, master_data, product_factory, admin, vendor_portal, admin_experiences, admin_products, admin_packages

logger = logging.getLogger(__name__)
from app.core.auth import require_admin, RedirectException


# ---------------------------------------------------------------------------
# Lifespan: DB connect / disconnect
# ---------------------------------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage startup and shutdown events."""
    await connect_to_mongo()
    from app.services.driver_service import DriverService
    await DriverService.initialize_indexes()
    yield
    await close_mongo_connection()


# ---------------------------------------------------------------------------
# Application factory
# ---------------------------------------------------------------------------

app = FastAPI(
    title="Bro Dewata – Boutique Tourism Marketplace",
    description="API & SSR backend for the Bro Dewata platform.",
    version="0.1.0",
    lifespan=lifespan,
)

# Static files (uploads, css, js, …)
app.mount("/static", StaticFiles(directory="static"), name="static")

# Jinja2 templates
templates = Jinja2Templates(directory="app/templates")
from app.core.config import settings
templates.env.globals["BASE_URL"] = settings.BASE_URL

@app.exception_handler(RedirectException)
async def redirect_exception_handler(request: Request, exc: RedirectException):
    return RedirectResponse(url=exc.url)

# ---------------------------------------------------------------------------
# Routers
# ---------------------------------------------------------------------------

from app.core.auth import require_admin

from app.routes import vendors, master_data, product_factory, admin, vendor_portal, admin_experiences, admin_products, admin_packages, public_destinations, driver_api, admin_drivers
app.include_router(vendors.router, prefix="/admin/vendors", tags=["Admin Vendors"])
app.include_router(master_data.router, prefix="/admin/master-data", tags=["Master Data"])
app.include_router(product_factory.router, prefix="/products", tags=["Product Factory"])
app.include_router(admin.router, prefix="/admin", tags=["Admin"])
app.include_router(admin_products.router, tags=["Admin Products"])
app.include_router(admin_packages.router, tags=["Admin Packages"])
app.include_router(vendor_portal.router, prefix="/admin/vendor", tags=["Vendor Portal"])
app.include_router(admin_experiences.router, prefix="/admin/experiences", tags=["Admin Experiences"])
app.include_router(public_destinations.router, prefix="/destinations", tags=["Public Destinations"])
app.include_router(driver_api.router, prefix="/api/driver", tags=["Driver API"])
app.include_router(admin_drivers.router, prefix="/api/admin", tags=["Admin Drivers"])


# ---------------------------------------------------------------------------
# Health-check
# ---------------------------------------------------------------------------

@app.get("/health", tags=["Health"])
async def health_check():
    """Simple liveness probe."""
    return {"status": "ok", "service": "bro-dewata"}


# ---------------------------------------------------------------------------
# Root – renders the Jinja2 base layout
# ---------------------------------------------------------------------------

def _home_image_url(path: str | None) -> str | None:
    if not path:
        return None
    if path.startswith(("http://", "https://", "/")):
        return path
    return f"/{path}"


def _home_price(pricing: dict | None) -> float | None:
    pricing = pricing or {}
    for key in ["min_charge", "base_price", "price_6h", "price_10h", "price_12h"]:
        value = pricing.get(key)
        if value not in (None, "", 0):
            return value
    return None


def _home_label(value: str | None, fallback: str = "Experience") -> str:
    if not value:
        return fallback
    return str(value).replace("_", " ").replace("-", " ").title()


def _property_type(doc: dict) -> str | None:
    t = doc.get("tipe_produk")
    return str(t).strip() if t else None


def _property_rating(doc: dict) -> float:
    try:
        if doc.get("rating") is not None:
            return float(doc.get("rating"))
    except (ValueError, TypeError):
        pass
    
    source = doc.get("source") or {}
    try:
        if source.get("rating") is not None:
            return float(source.get("rating"))
    except (ValueError, TypeError):
        pass
    
    return 0.0


def _property_review_count(doc: dict) -> int:
    try:
        if doc.get("user_ratings_total") is not None:
            return int(doc.get("user_ratings_total"))
        if doc.get("user_rating_count") is not None:
            return int(doc.get("user_rating_count"))
    except (ValueError, TypeError):
        pass
    
    source = doc.get("source") or {}
    try:
        if source.get("user_ratings_total") is not None:
            return int(source.get("user_ratings_total"))
        if source.get("user_rating_count") is not None:
            return int(source.get("user_rating_count"))
    except (ValueError, TypeError):
        pass
    
    return 0


def _property_cover_image(doc: dict) -> str | None:
    cover = doc.get("cover_url")
    if cover:
        return cover
    images = doc.get("images") or []
    if images and isinstance(images, list) and images[0]:
        return images[0]
    return None


def _property_has_valid_image(doc: dict) -> bool:
    return bool(_property_cover_image(doc))


async def _popular_categories_from_properties(limit: int = 8) -> list[dict]:
    properties_col = get_collection("properties")
    docs = await properties_col.find(
        {"is_published": {"$ne": False}, "tipe_produk": {"$nin": [None, ""]}},
        {"tipe_produk": 1, "rating": 1, "source": 1}
    ).to_list(length=2000)
    
    type_stats = {}
    for doc in docs:
        ptype = _property_type(doc)
        if not ptype:
            continue
        rating = _property_rating(doc)
        if ptype not in type_stats:
            type_stats[ptype] = {"count": 0, "max_rating": 0.0}
        type_stats[ptype]["count"] += 1
        if rating > type_stats[ptype]["max_rating"]:
            type_stats[ptype]["max_rating"] = rating
            
    sorted_types = sorted(type_stats.items(), key=lambda x: (x[1]["count"], x[1]["max_rating"]), reverse=True)
    
    results = []
    for ptype, stats in sorted_types[:limit]:
        results.append({
            "id": ptype,
            "label": _home_label(ptype),
            "description": f"Explore {stats['count']} {_home_label(ptype)} experiences in Bali."
        })
    
    logger.info("[Home Popular Categories] selected=%d types=%s", len(results), [r["id"] for r in results])
    return results


async def _popular_destinations_from_properties(limit: int = 6) -> list[dict]:
    properties_col = get_collection("properties")
    docs = await properties_col.find(
        {"is_published": {"$ne": False}, "tipe_produk": {"$nin": [None, ""]}}
    ).to_list(length=2000)
    
    candidates = []
    for doc in docs:
        if not _property_has_valid_image(doc):
            continue
        rating = _property_rating(doc)
        reviews = _property_review_count(doc)
        if rating < 4.0 or reviews < 30:
            continue
        doc["_parsed_rating"] = rating
        doc["_parsed_reviews"] = reviews
        candidates.append(doc)
        
    groups = {}
    for doc in candidates:
        ptype = _property_type(doc)
        if not ptype:
            continue
        groups.setdefault(ptype, []).append(doc)
        
    selected_docs = []
    for ptype, group_docs in groups.items():
        def sort_key(d):
            timestamp = d.get("updated_at") or d.get("created_at")
            try:
                ts_val = timestamp.timestamp()
            except AttributeError:
                ts_val = 0
            return (d["_parsed_rating"], d["_parsed_reviews"], ts_val)
            
        group_docs.sort(key=sort_key, reverse=True)
        selected_docs.append(group_docs[0])
        
    selected_docs.sort(key=lambda d: (d["_parsed_rating"], d["_parsed_reviews"]), reverse=True)
    
    results = []
    for doc in selected_docs[:limit]:
        ptype = _property_type(doc)
        category_slug = ptype.replace("_", "-")
        slug = doc.get("slug")
        nama = doc.get("nama_tempat") or doc.get("name") or slug or "Untitled Destination"
        href = f"/destinations/{category_slug}/{slug}" if slug else f"/destinations/{category_slug}"
        
        address = doc.get("alamat") or {}
        location = ", ".join(part for part in [address.get("kabupaten"), address.get("provinsi")] if part) or "Bali"
        
        results.append({
            "name": nama,
            "slug": slug,
            "category": _home_label(ptype, "Destination"),
            "location": location,
            "image": _home_image_url(_property_cover_image(doc)),
            "href": href,
            "rating": doc["_parsed_rating"],
            "reviews": doc["_parsed_reviews"]
        })
        
    log_info = [{"name": r["name"], "type": r["category"], "rating": r["rating"], "reviews": r["reviews"]} for r in results]
    logger.info("[Home Popular Destinations] candidates=%d selected_count=%d selected=%s", 
                len(candidates), len(results), log_info)
    return results


@app.get("/", response_class=HTMLResponse, tags=["Pages"])
async def index(request: Request):
    products_col = get_collection("products")
    properties_col = get_collection("properties")
    packages_col = get_collection("packages")

    # Fetch active tiers from master_tiers for transport section
    tiers_col = get_collection("master_tiers")
    active_tiers = await tiers_col.find({"is_active": {"$ne": False}}).to_list(length=100)
    
    # Sort tiers
    def tier_sort_key(tier):
        if "sort_order" in tier and tier["sort_order"] is not None:
            return (0, tier["sort_order"])
        manual_order = ["standard", "premium", "luxury", "minibus"]
        t_id = str(tier.get("id") or tier.get("id_slug") or tier.get("_id")).lower()
        if t_id in manual_order:
            return (1, manual_order.index(t_id))
        return (2, t_id)
        
    active_tiers.sort(key=tier_sort_key)
    
    popular_products = []
    for tier in active_tiers:
        pricing = tier.get("pricing") or {}
        distance = pricing.get("distance") or {}
        hourly = pricing.get("hourly") or {}
        
        # Calculate starting price
        starting_price = None
        min_charge = distance.get("min_charge")
        try:
            if min_charge and float(min_charge) > 0:
                starting_price = float(min_charge)
        except (ValueError, TypeError):
            pass
            
        if starting_price is None:
            candidates = []
            for p_val in [distance.get("base_price"), hourly.get("price_6h"), hourly.get("price_12h")]:
                try:
                    if p_val and float(p_val) > 0:
                        candidates.append(float(p_val))
                except (ValueError, TypeError):
                    pass
            if candidates:
                starting_price = min(candidates)
                
        currency = pricing.get("currency", "IDR")
        tier_id = str(tier.get("id") or tier.get("id_slug") or tier.get("_id")).lower()
        
        popular_products.append({
            "name": tier.get("label") or tier_id.title(),
            "slug": tier_id,
            "category_id": "transport",
            "description": tier.get("description") or "Private transport unit for Bali trips.",
            "image": _home_image_url(tier.get("cover_url")),
            "currency": currency,
            "price": starting_price,
            "href": f"/transportation?tier={tier_id}"
        })

    popular_categories = await _popular_categories_from_properties(limit=8)
    product_query = {"is_published": {"$ne": False}}

    destination_cards = await _popular_destinations_from_properties(limit=6)

    packages = await packages_col.find({"is_published": {"$ne": False}, "is_route_valid": True}).sort("updated_at", -1).to_list(length=4)
    package_cards = []
    for package in packages:
        preview = package.get("pricing_preview") or {}
        package_cards.append({
            "name": package.get("name") or "Curated Package",
            "slug": package.get("slug"),
            "category": _home_label(package.get("category_id"), "Package"),
            "location": _home_label(package.get("package_area"), "Bali"),
            "image": _home_image_url(package.get("cover_url")),
            "currency": preview.get("currency", "IDR"),
            "price": preview.get("estimated_total_for_2_adult") or preview.get("estimated_total_2_adults") or preview.get("unit_total"),
            "href": f"/products?category_id={package.get('category_id') or 'tour-package'}",
        })

    experience_cards = [
        {
            "name": product.get("name"),
            "slug": product.get("slug"),
            "category": product.get("name"),
            "location": "Bali",
            "description": product.get("description"),
            "image": product.get("image"),
            "currency": product.get("currency") or "IDR",
            "price": product.get("price"),
            "href": product.get("href"),
        }
        for product in popular_products
    ]
    hero_image = next((card.get("image") for card in [*package_cards, *destination_cards, *experience_cards] if card.get("image")), None)
    home_context = {
        "request": request,
        "title": "Bro Dewata - Bali Experiences, Tours, Transport & Destinations",
        "description": "Discover Bali experiences, private transport, destinations, and curated travel packages with Bro Dewata.",
        "categories": popular_categories,
        "experiences": experience_cards,
        "destinations": destination_cards,
        "packages": package_cards,
        "hero_image": hero_image,
        "stats": {
            "experiences": await products_col.count_documents(product_query),
            "destinations": await properties_col.count_documents({"is_published": {"$ne": False}}),
            "packages": await packages_col.count_documents({"is_published": {"$ne": False}, "is_route_valid": True}),
        },
    }
    return templates.TemplateResponse("public/home.html", home_context)


@app.get("/transportation", response_class=HTMLResponse, tags=["Pages"])
async def transportation(request: Request):
    context = {
        "request": request,
        "title": "Bro Dewata - Private Bali Transport & Airport Transfers",
        "description": "Premium and reliable private Bali transport, airport transfers, drop-offs, and self-drive rentals with local support.",
    }
    return templates.TemplateResponse("public/transportation.html", context)


@app.get("/transportation/airport-transfer", response_class=HTMLResponse, tags=["Pages"])
async def airport_transfer(request: Request):
    context = {
        "request": request,
        "title": "Airport Transfer Bali - Bro Dewata",
        "description": "Book private airport transfer from or to I Gusti Ngurah Rai International Airport with local support and clear transport options.",
        "google_maps_api_key": settings.GOOGLE_MAPS_API_KEY,
    }
    return templates.TemplateResponse("public/airport_transfer.html", context)


@app.get("/transportation/airport-transfer/result", response_class=HTMLResponse, tags=["Pages"])
async def airport_transfer_result(request: Request):
    context = {
        "request": request,
        "title": "Your Airport Transfer Options - Bro Dewata",
        "description": "Select from standard, premium, or luxury private airport transfers in Bali with customizable detours.",
        "google_maps_api_key": settings.GOOGLE_MAPS_API_KEY,
    }
    return templates.TemplateResponse("public/airport_transfer_result.html", context)


# Pydantic schema for search request
from pydantic import BaseModel, Field
from typing import List, Optional

class SearchRequest(BaseModel):
    transfer_type: str
    pickup_place_id: str
    pickup_name: str
    destination_place_id: str
    destination_name: str
    date: str
    time: str
    adults: int
    luggage: int
    selected_stop_place_ids: Optional[List[str]] = Field(default_factory=list)


@app.post("/api/airport-transfer/search")
async def api_airport_transfer_search(payload: SearchRequest):
    from app.services.airport_transfer_search import AirportTransferSearchService
    result = await AirportTransferSearchService.perform_search(
        transfer_type=payload.transfer_type,
        pickup_place_id=payload.pickup_place_id,
        pickup_name=payload.pickup_name,
        destination_place_id=payload.destination_place_id,
        destination_name=payload.destination_name,
        date=payload.date,
        time=payload.time,
        adults=payload.adults,
        luggage=payload.luggage,
        selected_stop_place_ids=payload.selected_stop_place_ids
    )
    return result


import json

def _render_combined_htmx_response(
    request: Request,
    search_response: dict,
    selected_stop_ids: list[str],
    active_vehicle_tier_id: str,
    category: str,
    error_message: str = None
) -> HTMLResponse:
    # 1. Resolve stop details to render Itinerary
    stops_details = []
    selected_stop_detail = None
    
    for stop_id in selected_stop_ids:
        found_detail = None
        for cat in search_response.get("optional_stops", {}):
            for place in search_response["optional_stops"][cat]:
                if place["place_id"] == stop_id:
                    found_detail = place
                    break
            if found_detail:
                break
        
        # Fallback for mock stops if the route hash changed
        if not found_detail and stop_id.startswith("mock_"):
            parts = stop_id.split("_")
            if len(parts) >= 4:
                cat = "_".join(parts[1:-2])
                try:
                    idx = int(parts[-1])
                    from app.services.google_maps_cache import MOCK_PLACES
                    if cat in MOCK_PLACES and 0 <= idx < len(MOCK_PLACES[cat]):
                        mock_item = MOCK_PLACES[cat][idx]
                        found_detail = {
                            "place_id": stop_id,
                            "name": mock_item["name"],
                            "formatted_address": mock_item["formatted_address"],
                            "category": cat,
                            "rating": mock_item["rating"],
                            "user_rating_count": mock_item["user_rating_count"],
                            "detour_duration_text": "+10 min" if idx == 0 else ("+15 min" if idx == 1 else "+20 min")
                        }
                except (ValueError, IndexError):
                    pass

        if found_detail:
            stops_details.append(found_detail)
            selected_stop_detail = found_detail

    if not selected_stop_detail and stops_details:
        selected_stop_detail = stops_details[0]

    # 2. Render stop cards for the current category
    # Filter: only show places with rating >= 4.0, max 6 results
    all_places = search_response.get("optional_stops", {}).get(category, [])
    places = [p for p in all_places if p.get("rating", 0) >= 4.0][:6]
    search_failed = search_response.get("search_failures", {}).get(category, False)
    logger.info("[HTMX RENDER] Rendering _stop_cards.html. category=%s, stops_found=%d (filtered from %d), search_failed=%s",
                category, len(places), len(all_places), search_failed)
    stop_cards_html = templates.get_template("partials/transportation/_stop_cards.html").render(
        request=request,
        places=places,
        selected_stop_ids=selected_stop_ids,
        category=category,
        error_message=error_message,
        search_failed=search_failed
    )

    # 3. Render itinerary partial with OOB swap target
    logger.info("[HTMX RENDER] Rendering _route_itinerary.html. stops_details=%s", [s.get("name") for s in stops_details])
    itinerary_html = templates.get_template("partials/transportation/_route_itinerary.html").render(
        request=request,
        pickup_name=search_response["route"]["pickup"]["name"],
        destination_name=search_response["route"]["destination"]["name"],
        stops=stops_details
    )

    # 4. Render estimated total partial with OOB swap target
    chosen_tier = next((v for v in search_response.get("vehicle_options", []) if v["id"] == active_vehicle_tier_id), None)
    if not chosen_tier and search_response.get("vehicle_options"):
        chosen_tier = search_response["vehicle_options"][0]

    pricing_breakdown = chosen_tier["price_breakdown"] if chosen_tier else {}
    base_price = pricing_breakdown.get("raw_price", 0.0)
    stop_fee = pricing_breakdown.get("restaurant_stop_fee", 0.0)
    total = pricing_breakdown.get("total", 0.0)

    logger.info("[HTMX TOTAL] base=%s stop_fee=%s total=%s vehicle=%s",
                base_price, stop_fee, total, chosen_tier.get("label") if chosen_tier else "None")

    estimated_total_html = templates.get_template("partials/transportation/_estimated_total.html").render(
        request=request,
        vehicle_label=chosen_tier["label"] if chosen_tier else "Vehicle",
        base_price=base_price,
        restaurant_stop_fee=stop_fee,
        total=total,
        selected_stops=stops_details,
        selected_stop=selected_stop_detail
    )

    # 5. Build client synchronization script
    search_response_json = json.dumps(search_response)
    selected_stop_ids_json = json.dumps(selected_stop_ids)

    sync_script_html = f"""
    <script>
      (function() {{
        // Update client searchResponse state
        window.searchResponse = {search_response_json};

        // Sync sessionStorage
        sessionStorage.setItem("last_search_response", JSON.stringify(window.searchResponse));

        // Sync hidden input stops IDs
        const formInput = document.getElementById("form-selected-stop-place-ids");
        if (formInput) {{
          formInput.value = {selected_stop_ids_json}.join(",");
        }}

        // Redraw Google Route and markers
        if (typeof window.drawGoogleRoute === "function") {{
          window.drawGoogleRoute();
        }}

        // Run direct client-side dynamic renders immediately to prevent lag
        if (typeof window.renderItineraryClientSide === "function") {{
          window.renderItineraryClientSide();
        }}
        if (typeof window.renderEstimatedTotalClientSide === "function") {{
          window.renderEstimatedTotalClientSide();
        }}
        if (typeof window.updateVehicleDisplayVisuals === "function") {{
          window.updateVehicleDisplayVisuals();
        }}
      }})();
    </script>
    """

    # --- OOB (Out-Of-Band) strategy ---
    # The main hx-target is #stops-grid (innerHTML):
    #   - stop_cards_html goes into #stops-grid directly
    #   - sync_script_html also goes into #stops-grid (HTMX executes scripts in main swap target)
    # itinerary and estimated_total use hx-swap-oob so HTMX routes them
    # to their own containers without polluting the carousel.
    combined_html = f"""
    {stop_cards_html}
    {sync_script_html}
    <div id="itinerary-container" hx-swap-oob="innerHTML">{itinerary_html}</div>
    <div id="estimated-total-container" hx-swap-oob="innerHTML">{estimated_total_html}</div>
    """

    return HTMLResponse(content=combined_html)


@app.get("/transportation/airport-transfer/stops", response_class=HTMLResponse)
async def get_airport_transfer_stops(request: Request, category: str = "restaurant"):
    logger.info("[HTMX STOPS] Endpoint called: GET /transportation/airport-transfer/stops")
    try:
        params = request.query_params
        pickup_place_id = params.get("pickup_place_id")
        pickup_name = params.get("pickup_name", "")
        destination_place_id = params.get("destination_place_id")
        destination_name = params.get("destination_name", "")
        selected_stops_str = params.get("selected_stop_place_ids") or ""
        selected_stop_ids = [s.strip() for s in selected_stops_str.split(",") if s.strip()]

        logger.info("[HTMX STOPS] category=%s, pickup_place_id=%s, destination_place_id=%s, selected_stop_ids=%s",
                    category, pickup_place_id, destination_place_id, selected_stop_ids)

        from app.services.google_maps_cache import GoogleMapsCacheService
        route_doc, _ = await GoogleMapsCacheService.get_route(
            pickup_place_id=pickup_place_id,
            pickup_name=pickup_name,
            destination_place_id=destination_place_id,
            destination_name=destination_name,
            intermediate_stops=[]
        )
        encoded_polyline = route_doc.get("encoded_polyline", "")
        route_hash = route_doc.get("route_hash", "")

        stops_doc, _ = await GoogleMapsCacheService.search_along_route(
            route_hash=route_hash,
            encoded_polyline=encoded_polyline,
            category=category
        )
        all_places = stops_doc.get("places", [])
        # Filter: only show places with rating >= 4.0, limit to max 6
        places = [p for p in all_places if p.get("rating", 0) >= 4.0][:6]
        search_failed = stops_doc.get("search_failed", False)
        logger.info("[HTMX STOPS] Stops found count=%d (filtered from %d), search_failed=%s",
                    len(places), len(all_places), search_failed)

        return templates.TemplateResponse(
            "partials/transportation/_stop_cards.html",
            {
                "request": request,
                "places": places,
                "selected_stop_ids": selected_stop_ids,
                "category": category,
                "search_failed": search_failed
            }
        )
    except Exception as e:
        logger.error("[HTMX STOPS] Exception occurred in get_airport_transfer_stops", exc_info=True)
        raise e


@app.post("/transportation/airport-transfer/stops/add", response_class=HTMLResponse)
async def add_airport_transfer_stop(request: Request, stop_id: str):
    logger.info("[HTMX ADD STOP] Endpoint called: POST /transportation/airport-transfer/stops/add?stop_id=%s", stop_id)
    try:
        form_data = await request.form()
        pickup_place_id = form_data.get("pickup_place_id")
        pickup_name = form_data.get("pickup_name", "")
        destination_place_id = form_data.get("destination_place_id")
        destination_name = form_data.get("destination_name", "")
        date = form_data.get("date", "")
        time = form_data.get("time", "")
        adults = int(form_data.get("adults") or 2)
        luggage = int(form_data.get("luggage") or 2)
        active_vehicle_tier_id = form_data.get("active_vehicle_tier_id")
        transfer_type = form_data.get("transfer_type", "Arrival")
        category = form_data.get("category", "restaurant")

        selected_stops_str = form_data.get("selected_stop_place_ids") or ""
        selected_stop_ids = [s.strip() for s in selected_stops_str.split(",") if s.strip()]

        logger.info("[HTMX ADD STOP] Input state: stop_id=%s, category=%s, pickup=%s, destination=%s, current_stops=%s",
                    stop_id, category, pickup_name, destination_name, selected_stop_ids)

        error_message = None
        if stop_id not in selected_stop_ids:
            if len(selected_stop_ids) >= 3:
                error_message = "Maximum 3 stops allowed."
                logger.warning("[HTMX ADD STOP] Stop limit exceeded: len=%d", len(selected_stop_ids))
            else:
                selected_stop_ids.append(stop_id)
                logger.info("[HTMX ADD STOP] Stop added to selection: current_stops=%s", selected_stop_ids)

        from app.services.airport_transfer_search import AirportTransferSearchService
        search_response = await AirportTransferSearchService.perform_search(
            transfer_type=transfer_type,
            pickup_place_id=pickup_place_id,
            pickup_name=pickup_name,
            destination_place_id=destination_place_id,
            destination_name=destination_name,
            date=date,
            time=time,
            adults=adults,
            luggage=luggage,
            selected_stop_place_ids=selected_stop_ids
        )

        return _render_combined_htmx_response(
            request=request,
            search_response=search_response,
            selected_stop_ids=selected_stop_ids,
            active_vehicle_tier_id=active_vehicle_tier_id,
            category=category,
            error_message=error_message
        )
    except Exception as e:
        logger.error("[HTMX ADD STOP] Exception occurred in add_airport_transfer_stop", exc_info=True)
        raise e


@app.post("/transportation/airport-transfer/stops/remove", response_class=HTMLResponse)
async def remove_airport_transfer_stop(request: Request, stop_id: str):
    logger.info("[HTMX REMOVE STOP] Endpoint called: POST /transportation/airport-transfer/stops/remove?stop_id=%s", stop_id)
    try:
        form_data = await request.form()
        pickup_place_id = form_data.get("pickup_place_id")
        pickup_name = form_data.get("pickup_name", "")
        destination_place_id = form_data.get("destination_place_id")
        destination_name = form_data.get("destination_name", "")
        date = form_data.get("date", "")
        time = form_data.get("time", "")
        adults = int(form_data.get("adults") or 2)
        luggage = int(form_data.get("luggage") or 2)
        active_vehicle_tier_id = form_data.get("active_vehicle_tier_id")
        transfer_type = form_data.get("transfer_type", "Arrival")
        category = form_data.get("category", "restaurant")

        selected_stops_str = form_data.get("selected_stop_place_ids") or ""
        selected_stop_ids = [s.strip() for s in selected_stops_str.split(",") if s.strip()]

        logger.info("[HTMX REMOVE STOP] Input state: stop_id=%s, category=%s, pickup=%s, destination=%s, current_stops=%s",
                    stop_id, category, pickup_name, destination_name, selected_stop_ids)

        if stop_id in selected_stop_ids:
            selected_stop_ids.remove(stop_id)
            logger.info("[HTMX REMOVE STOP] Stop removed from selection: current_stops=%s", selected_stop_ids)

        from app.services.airport_transfer_search import AirportTransferSearchService
        search_response = await AirportTransferSearchService.perform_search(
            transfer_type=transfer_type,
            pickup_place_id=pickup_place_id,
            pickup_name=pickup_name,
            destination_place_id=destination_place_id,
            destination_name=destination_name,
            date=date,
            time=time,
            adults=adults,
            luggage=luggage,
            selected_stop_place_ids=selected_stop_ids
        )

        return _render_combined_htmx_response(
            request=request,
            search_response=search_response,
            selected_stop_ids=selected_stop_ids,
            active_vehicle_tier_id=active_vehicle_tier_id,
            category=category
        )
    except Exception as e:
        logger.error("[HTMX REMOVE STOP] Exception occurred in remove_airport_transfer_stop", exc_info=True)
        raise e
