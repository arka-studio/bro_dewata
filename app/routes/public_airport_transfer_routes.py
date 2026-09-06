from __future__ import annotations

import html
import re
from datetime import datetime

from fastapi import HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse

from app.core.config import settings
from app.routes import admin_products, airport_transfer_booking_routes
from app.services.airport_transfer_search import AirportTransferSearchService
from app.services.passenger_luggage_validation import (
    PassengerLuggageValidationError,
    validate_passenger_luggage,
)
from app.services.airport_transfer_structured_data_service import (
    build_airport_transfer_structured_data,
)

router = admin_products.router
templates = airport_transfer_booking_routes.templates

AIRPORT_TRANSFER_TITLE = "Bali Airport Transfer from Ngurah Rai Airport | Bro Dewata"
AIRPORT_TRANSFER_DESCRIPTION = (
    "Book a private Bali airport transfer from Ngurah Rai Airport (DPS) to Ubud, "
    "Canggu, Seminyak, Kuta, Sanur, Nusa Dua and destinations across Bali."
)
AIRPORT_TRANSFER_FALLBACK_HERO = "/static/uploads/units/tier-luxury-e39e56.webp"

_AIRPORT_TRANSFER_HERO_RE = re.compile(
    r"<img\b(?=[^>]*\balt=[\"']Premium airport pickup in Bali[\"'])"
    r"[^>]*\bsrc=[\"']([^\"']+)[\"'][^>]*>",
    flags=re.IGNORECASE,
)

STOP_CATEGORIES = {
    "restaurant",
    "coffee_shop",
    "convenience_store",
    "pharmacy",
    "atm",
    "mini_market",
}


def _parse_stop_ids(value: str | list[str] | None) -> list[str]:
    if not value:
        return []
    if isinstance(value, list):
        values = value
    else:
        values = str(value).split(",")
    return [str(item).strip() for item in values if str(item).strip()]


def _today_iso() -> str:
    return datetime.now().date().isoformat()


def _airport_transfer_hero_from_html(page_html: str) -> str:
    match = _AIRPORT_TRANSFER_HERO_RE.search(page_html)
    if not match:
        return AIRPORT_TRANSFER_FALLBACK_HERO
    return html.unescape(match.group(1)).strip() or AIRPORT_TRANSFER_FALLBACK_HERO


def _airport_transfer_seo_content() -> str:
    return """
<section id="airport-transfer-seo" aria-labelledby="airport-transfer-seo-title" class="px-5 md:px-16 max-w-6xl mx-auto pb-24">
  <div class="grid gap-10">
    <div class="max-w-3xl">
      <p class="text-sm font-bold uppercase tracking-widest text-primary mb-3">Bali Airport Transportation</p>
      <h2 id="airport-transfer-seo-title" class="text-3xl md:text-4xl font-extrabold tracking-tight text-on-surface mb-5">Private Bali Airport Transfer</h2>
      <p class="text-lg leading-8 text-on-surface-variant mb-4">
        Arriving in Bali should be simple. Bro Dewata provides private airport transfers between I Gusti Ngurah Rai International Airport (DPS) and destinations across Bali.
      </p>
      <p class="text-base leading-7 text-on-surface-variant">
        Choose your pickup location, destination and number of passengers to find a suitable vehicle for your journey. Airport pickup and drop-off options are available for travellers staying in Ubud, Canggu, Seminyak, Kuta, Sanur, Nusa Dua, Jimbaran, Uluwatu and other destinations across Bali.
      </p>
    </div>

    <div>
      <h2 class="text-2xl md:text-3xl font-extrabold text-on-surface mb-6">Bali Airport Transfer Destinations</h2>
      <div class="grid sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <a href="/transportation/airport-transfer/ubud" class="rounded-2xl border border-outline-variant/30 bg-surface-container-lowest p-5 hover:border-primary/40 transition-colors">
          <h3 class="font-bold text-on-surface mb-2">Airport Transfer to Ubud</h3>
          <p class="text-sm leading-6 text-on-surface-variant">Private transportation from Bali Airport to Ubud hotels, villas and accommodations.</p>
        </a>
        <a href="/transportation/airport-transfer/canggu" class="rounded-2xl border border-outline-variant/30 bg-surface-container-lowest p-5 hover:border-primary/40 transition-colors">
          <h3 class="font-bold text-on-surface mb-2">Airport Transfer to Canggu</h3>
          <p class="text-sm leading-6 text-on-surface-variant">Arrange a direct private transfer from Ngurah Rai Airport to Canggu.</p>
        </a>
        <a href="/transportation/airport-transfer/seminyak" class="rounded-2xl border border-outline-variant/30 bg-surface-container-lowest p-5 hover:border-primary/40 transition-colors">
          <h3 class="font-bold text-on-surface mb-2">Airport Transfer to Seminyak</h3>
          <p class="text-sm leading-6 text-on-surface-variant">Travel directly from DPS Airport to your Seminyak accommodation.</p>
        </a>
        <a href="/transportation/airport-transfer/kuta" class="rounded-2xl border border-outline-variant/30 bg-surface-container-lowest p-5 hover:border-primary/40 transition-colors">
          <h3 class="font-bold text-on-surface mb-2">Airport Transfer to Kuta</h3>
          <p class="text-sm leading-6 text-on-surface-variant">Book private airport transportation between DPS and Kuta.</p>
        </a>
        <a href="/transportation/airport-transfer/sanur" class="rounded-2xl border border-outline-variant/30 bg-surface-container-lowest p-5 hover:border-primary/40 transition-colors">
          <h3 class="font-bold text-on-surface mb-2">Airport Transfer to Sanur</h3>
          <p class="text-sm leading-6 text-on-surface-variant">Travel from Ngurah Rai Airport to Sanur by private vehicle.</p>
        </a>
        <a href="/transportation/airport-transfer/nusa-dua" class="rounded-2xl border border-outline-variant/30 bg-surface-container-lowest p-5 hover:border-primary/40 transition-colors">
          <h3 class="font-bold text-on-surface mb-2">Airport Transfer to Nusa Dua</h3>
          <p class="text-sm leading-6 text-on-surface-variant">Arrange private transportation to Nusa Dua resorts and hotels.</p>
        </a>
        <a href="/transportation/airport-transfer/jimbaran" class="rounded-2xl border border-outline-variant/30 bg-surface-container-lowest p-5 hover:border-primary/40 transition-colors">
          <h3 class="font-bold text-on-surface mb-2">Airport Transfer to Jimbaran</h3>
          <p class="text-sm leading-6 text-on-surface-variant">Private airport pickup and drop-off for Jimbaran stays.</p>
        </a>
        <a href="/transportation/airport-transfer/uluwatu" class="rounded-2xl border border-outline-variant/30 bg-surface-container-lowest p-5 hover:border-primary/40 transition-colors">
          <h3 class="font-bold text-on-surface mb-2">Airport Transfer to Uluwatu</h3>
          <p class="text-sm leading-6 text-on-surface-variant">Travel directly between Bali Airport and Uluwatu.</p>
        </a>
      </div>
    </div>

    <div class="grid md:grid-cols-2 gap-10">
      <div>
        <h2 class="text-2xl font-extrabold text-on-surface mb-5">How Our Bali Airport Transfer Works</h2>
        <ol class="space-y-4 text-on-surface-variant">
          <li><strong class="text-on-surface">1. Choose your route.</strong> Select airport pickup or drop-off and enter your destination.</li>
          <li><strong class="text-on-surface">2. Enter your travel details.</strong> Provide your travel date, passenger count and required trip information.</li>
          <li><strong class="text-on-surface">3. Get a vehicle recommendation.</strong> The booking flow uses your trip requirements to identify a suitable option.</li>
          <li><strong class="text-on-surface">4. Confirm your booking.</strong> Review the transfer details and continue through the existing booking process.</li>
        </ol>
      </div>
      <div>
        <h2 class="text-2xl font-extrabold text-on-surface mb-5">Airport Pickup at Ngurah Rai International Airport</h2>
        <p class="text-base leading-7 text-on-surface-variant">
          A pre-arranged airport transfer gives you a direct transportation option from Ngurah Rai International Airport (DPS) to your accommodation. You can arrange your Bali airport pickup before your trip and use the same service for an airport drop-off when your stay is over.
        </p>
      </div>
    </div>

    <div>
      <h2 class="text-2xl font-extrabold text-on-surface mb-5">Bali Airport Transfer Vehicle Options</h2>
      <div class="grid sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <div class="rounded-2xl bg-surface-container-low p-5"><h3 class="font-bold mb-2">Standard</h3><p class="text-sm leading-6 text-on-surface-variant">A practical option for everyday airport transfers.</p></div>
        <div class="rounded-2xl bg-surface-container-low p-5"><h3 class="font-bold mb-2">Premium Van</h3><p class="text-sm leading-6 text-on-surface-variant">A larger option for travellers needing additional passenger and luggage capacity.</p></div>
        <div class="rounded-2xl bg-surface-container-low p-5"><h3 class="font-bold mb-2">Luxury SUV</h3><p class="text-sm leading-6 text-on-surface-variant">A premium option for travellers looking for additional comfort.</p></div>
        <div class="rounded-2xl bg-surface-container-low p-5"><h3 class="font-bold mb-2">Minibus</h3><p class="text-sm leading-6 text-on-surface-variant">Available for larger groups and special transportation requirements.</p></div>
      </div>
    </div>

    <div>
      <h2 class="text-2xl font-extrabold text-on-surface mb-5">Why Choose Bro Dewata for Your Bali Airport Transfer?</h2>
      <div class="grid sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <div class="rounded-2xl border border-outline-variant/30 p-5"><h3 class="font-bold mb-2">Private transportation</h3><p class="text-sm leading-6 text-on-surface-variant">Travel directly between the airport and your destination.</p></div>
        <div class="rounded-2xl border border-outline-variant/30 p-5"><h3 class="font-bold mb-2">Flexible destinations</h3><p class="text-sm leading-6 text-on-surface-variant">Choose destinations throughout Bali.</p></div>
        <div class="rounded-2xl border border-outline-variant/30 p-5"><h3 class="font-bold mb-2">Vehicle recommendations</h3><p class="text-sm leading-6 text-on-surface-variant">Match your trip requirements with a suitable vehicle option.</p></div>
        <div class="rounded-2xl border border-outline-variant/30 p-5"><h3 class="font-bold mb-2">Arrival and departure</h3><p class="text-sm leading-6 text-on-surface-variant">Book airport pickup or drop-off around your Bali trip.</p></div>
      </div>
    </div>

    <div>
      <h2 class="text-2xl font-extrabold text-on-surface mb-5">Bali Airport Transfer FAQ</h2>
      <div class="divide-y divide-outline-variant/30 border-y border-outline-variant/30">
        <details class="py-5"><summary class="font-bold cursor-pointer">How do I book a Bali airport transfer?</summary><p class="mt-3 text-sm leading-6 text-on-surface-variant">Enter your pickup location, destination, travel date and passenger information in the booking form on this page. The existing booking flow will provide the available transfer option for your journey.</p></details>
        <details class="py-5"><summary class="font-bold cursor-pointer">Where is the Bali airport?</summary><p class="mt-3 text-sm leading-6 text-on-surface-variant">Bali's main international airport is I Gusti Ngurah Rai International Airport, also known as DPS Airport or Denpasar Airport.</p></details>
        <details class="py-5"><summary class="font-bold cursor-pointer">Do you provide airport transfers to Ubud?</summary><p class="mt-3 text-sm leading-6 text-on-surface-variant">Yes. Bali airport transfers can be arranged between Ngurah Rai Airport and Ubud.</p></details>
        <details class="py-5"><summary class="font-bold cursor-pointer">Do you provide airport transfers to Canggu and Seminyak?</summary><p class="mt-3 text-sm leading-6 text-on-surface-variant">Yes. Private transportation can be arranged between Bali Airport and destinations including Canggu and Seminyak.</p></details>
        <details class="py-5"><summary class="font-bold cursor-pointer">Do you provide airport drop-off?</summary><p class="mt-3 text-sm leading-6 text-on-surface-variant">Yes. The service supports both airport pickup and airport drop-off.</p></details>
        <details class="py-5"><summary class="font-bold cursor-pointer">Can I book a transfer for a group?</summary><p class="mt-3 text-sm leading-6 text-on-surface-variant">Yes. Vehicle recommendations can take passenger and luggage requirements into account, including larger vehicle options for groups.</p></details>
      </div>
    </div>

    <div class="rounded-3xl bg-primary text-on-primary p-8 md:p-10 flex flex-col md:flex-row md:items-center md:justify-between gap-6">
      <div><h2 class="text-2xl md:text-3xl font-extrabold mb-2">Ready to Book Your Bali Airport Transfer?</h2><p class="text-on-primary/90">Choose your route, enter your travel details and find the right vehicle for your trip.</p></div>
      <a href="#booking-widget" class="inline-flex shrink-0 items-center justify-center rounded-full bg-white px-7 py-3 font-bold text-primary hover:opacity-90 transition-opacity">Get Best Price</a>
    </div>
  </div>
</section>
"""


def _inject_airport_transfer_seo_content(response):
    marker = 'id="airport-transfer-seo"'
    body = getattr(response, "body", b"")
    if not body:
        return response

    page_html = body.decode("utf-8") if isinstance(body, (bytes, bytearray)) else str(body)
    if marker in page_html:
        return response

    seo_content = _airport_transfer_seo_content()
    if "</main>" in page_html:
        updated = page_html.replace("</main>", f"{seo_content}</main>", 1)
    elif "</body>" in page_html:
        updated = page_html.replace("</body>", f"{seo_content}</body>", 1)
    else:
        return response

    response.body = updated.encode("utf-8")
    response.headers["content-length"] = str(len(response.body))
    return response


def _inject_airport_transfer_json_ld(response):
    marker = 'id="airport-transfer-json-ld"'
    body = getattr(response, "body", b"")
    if not body:
        return response

    page_html = body.decode("utf-8") if isinstance(body, (bytes, bytearray)) else str(body)
    if marker in page_html or "</head>" not in page_html:
        return response

    json_ld = build_airport_transfer_structured_data(
        title=AIRPORT_TRANSFER_TITLE,
        description=AIRPORT_TRANSFER_DESCRIPTION,
        hero_image=_airport_transfer_hero_from_html(page_html),
    )
    script = (
        '<script id="airport-transfer-json-ld" type="application/ld+json">'
        f"{json_ld}</script>\n"
    )
    updated = page_html.replace("</head>", f"{script}</head>", 1)
    response.body = updated.encode("utf-8")
    response.headers["content-length"] = str(len(response.body))
    return response


@router.get("/transportation/airport-transfer", response_class=HTMLResponse, tags=["Transportation"])
async def airport_transfer_page(request: Request):
    response = templates.TemplateResponse(
        "public/airport_transfer.html",
        {
            "request": request,
            "title": AIRPORT_TRANSFER_TITLE,
            "description": AIRPORT_TRANSFER_DESCRIPTION,
            "google_maps_api_key": settings.GOOGLE_MAPS_API_KEY,
        },
    )
    response = _inject_airport_transfer_seo_content(response)
    return _inject_airport_transfer_json_ld(response)


@router.get("/transportation/airport-transfer/stops", response_class=HTMLResponse, tags=["Transportation"])
async def airport_transfer_stops(
    request: Request,
    pickup_place_id: str = Query(""),
    pickup_name: str = Query(""),
    destination_place_id: str = Query(""),
    destination_name: str = Query(""),
    date: str = Query(""),
    time: str = Query(""),
    adults: int = Query(2),
    luggage: int = Query(2),
    selected_stop_place_ids: str = Query(""),
    category: str = Query("restaurant"),
    transfer_type: str = Query("Arrival"),
):
    category = category if category in STOP_CATEGORIES else "restaurant"
    selected_stop_ids = _parse_stop_ids(selected_stop_place_ids)

    if not pickup_place_id or not destination_place_id:
        return templates.TemplateResponse(
            "partials/transportation/_stop_cards.html",
            {
                "request": request,
                "category": category,
                "places": [],
                "selected_stop_ids": selected_stop_ids,
                "search_failed": False,
                "error_message": "Route details are missing. Please search again.",
            },
            status_code=200,
        )

    try:
        result = await AirportTransferSearchService.perform_search(
            transfer_type=transfer_type or "Arrival",
            pickup_place_id=pickup_place_id,
            pickup_name=pickup_name,
            destination_place_id=destination_place_id,
            destination_name=destination_name,
            date=date or _today_iso(),
            time=time or "09:00",
            adults=adults or 2,
            luggage=luggage or 2,
            selected_stop_place_ids=selected_stop_ids,
        )
        optional_stops = result.get("optional_stops") or {}
        places = optional_stops.get(category) or []
        search_failed = bool((result.get("search_failures") or {}).get(category))
    except Exception:
        return templates.TemplateResponse(
            "partials/transportation/_stop_cards.html",
            {
                "request": request,
                "category": category,
                "places": [],
                "selected_stop_ids": selected_stop_ids,
                "search_failed": True,
                "error_message": f"Failed to load {category.replace('_', ' ')} stops.",
            },
            status_code=200,
        )

    return templates.TemplateResponse(
        "partials/transportation/_stop_cards.html",
        {
            "request": request,
            "category": category,
            "places": places,
            "selected_stop_ids": selected_stop_ids,
            "search_failed": search_failed,
            "error_message": None,
        },
    )


@router.post("/api/airport-transfer/search", tags=["Transportation"])
async def airport_transfer_search(request: Request):
    try:
        payload = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid search payload") from exc

    required = [
        "transfer_type",
        "pickup_place_id",
        "pickup_name",
        "destination_place_id",
        "destination_name",
        "date",
        "time",
    ]
    for key in required:
        if not payload.get(key):
            raise HTTPException(status_code=422, detail=f"{key} is required")

    try:
        adults, luggage = validate_passenger_luggage(
            payload.get("adults", 1),
            payload.get("luggage", 0),
        )
    except PassengerLuggageValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    try:
        result = await AirportTransferSearchService.perform_search(
            transfer_type=str(payload.get("transfer_type") or "Arrival"),
            pickup_place_id=str(payload["pickup_place_id"]),
            pickup_name=str(payload["pickup_name"]),
            destination_place_id=str(payload["destination_place_id"]),
            destination_name=str(payload["destination_name"]),
            date=str(payload["date"]),
            time=str(payload["time"]),
            adults=adults,
            luggage=luggage,
            selected_stop_place_ids=payload.get("selected_stop_place_ids") or [],
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail="Airport transfer search failed") from exc

    result["service_type"] = "airport_transfer"
    return JSONResponse(result)
