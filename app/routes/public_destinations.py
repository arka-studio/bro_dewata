from fastapi import APIRouter, Request, Query, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates
import logging
import httpx
import json
import re
from datetime import datetime, timezone
from urllib.parse import quote
from app.core.database import get_collection
from app.routes.product_factory import _humanize_label, _image_url

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")
from app.core.config import settings
templates.env.globals["BASE_URL"] = settings.BASE_URL
logger = logging.getLogger(__name__)

HERO_CONTENT = {
    "temple": {
        "title": "Temple Destinations in Bali",
        "subtitle": "Discover peaceful temples, sacred sites, and cultural landmarks across Bali."
    },
    "water-sport": {
        "title": "Water Sport Experiences in Bali",
        "subtitle": "Explore exciting water activities and ocean adventures around Bali."
    },
    "hiking-trail": {
        "title": "Hiking Trails in Bali",
        "subtitle": "Find scenic routes, nature walks, and outdoor adventures across Bali."
    },
    "tourist-attraction": {
        "title": "Tourist Attractions in Bali",
        "subtitle": "Explore curated places and must-visit attractions across Bali."
    },
    "point-of-interest": {
        "title": "Points of Interest in Bali",
        "subtitle": "Discover unique landmarks, hidden gems, and notable places around Bali."
    },
    "default": {
        "title": "Explore Bali Destinations",
        "subtitle": "Discover curated destinations and experiences across Bali."
    }
}

def _home_sort_key(doc: dict) -> tuple:
    timestamp = doc.get("updated_at") or doc.get("created_at")
    try:
        timestamp_value = timestamp.timestamp()
    except AttributeError:
        timestamp_value = 0
        
    images = doc.get("images") or []
    has_images = bool(images and images[0])
    
    return (
        1 if doc.get("is_popular") is True else 0,
        1 if has_images else 0,
        timestamp_value,
    )


def _rating_from_property(prop: dict) -> str | None:
    """Return rating from property data, falling back to Google source rating."""
    value = prop.get("rating")
    if value in (None, ""):
        value = (prop.get("source") or {}).get("rating")

    try:
        rating = float(value)
    except (TypeError, ValueError):
        return None

    if rating <= 0:
        return None

    return f"{rating:.1f}"


def _build_destination_card(prop: dict, fallback_type: str) -> dict:
    address = prop.get("alamat") or {}
    images = prop.get("images") or []
    location = ", ".join(part for part in [address.get("kabupaten"), address.get("provinsi")] if part) or "Bali"

    description = prop.get("meta_data", {}).get("description")
    if not description:
        html_content = prop.get("konten_halaman_website") or ""
        text_content = html_content.replace("<p>", "").replace("</p>", "").replace("<b>", "").replace("</b>", "").replace("<br>", " ").strip()
        description = text_content[:150] + "..." if len(text_content) > 150 else text_content

    prop_slug = prop.get("slug") or ""
    prop_tipe = prop.get("tipe_produk") or fallback_type
    prop_cat_slug = str(prop_tipe).replace("_", "-")
    card_href = f"/destinations/{prop_cat_slug}/{prop_slug}" if prop_slug else f"/destinations/{prop_cat_slug}"

    return {
        "name": prop.get("nama_tempat") or prop_slug or "Untitled Destination",
        "slug": prop_slug,
        "category": _humanize_label(prop.get("tipe_produk")),
        "location": location,
        "description": description,
        "image": _image_url(images[0] if images else None),
        "href": card_href,
        "rating": _rating_from_property(prop),
    }


async def _property_counts_by_area() -> dict[str, int]:
    counts: dict[str, int] = {}
    cursor = get_collection("properties").aggregate(
        [
            {
                "$match": {
                    "area_slug": {"$type": "string", "$ne": ""},
                    "is_published": {"$ne": False},
                    "hidden": {"$ne": True},
                }
            },
            {"$group": {"_id": "$area_slug", "count": {"$sum": 1}}},
        ]
    )
    for row in await cursor.to_list(length=5000):
        slug = str(row.get("_id") or "").strip()
        if slug:
            counts[slug] = int(row.get("count") or 0)
    return counts


async def _load_destination_areas() -> list[dict]:
    collection = get_collection("destination_areas")
    docs = await collection.find(
        {"is_published": True, "is_archived": {"$ne": True}}
    ).sort([("display_order", 1), ("name", 1)]).to_list(length=1000)
    return docs


PAGE_SIZE = 9
DEFAULT_GEMINI_MODEL = "gemini-2.5-flash"


def _gemini_model_name() -> str:
    """Return configured Gemini model name without the optional models/ prefix."""
    model = (getattr(settings, "GEMINI_MODEL", "") or DEFAULT_GEMINI_MODEL).strip()
    if model.startswith("models/"):
        model = model.removeprefix("models/").strip()
    return model or DEFAULT_GEMINI_MODEL


def _gemini_generate_content_url(model: str) -> str:
    return f"https://generativelanguage.googleapis.com/v1beta/models/{quote(model, safe='')}:generateContent"


def _normalize_ai_html(value: str | None) -> str:
    """Convert common AI Markdown artifacts to simple HTML fragments."""
    if not value:
        return ""

    html = str(value).strip()
    html = re.sub(r"^```(?:html|json)?", "", html, flags=re.IGNORECASE).strip()
    html = re.sub(r"```$", "", html).strip()
    html = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", html)
    return html


@router.get("/", response_class=HTMLResponse)
async def destinations_hub(request: Request):
    areas = await _load_destination_areas()
    property_counts = await _property_counts_by_area()

    cards = []
    for area in areas:
        slug = str(area.get("slug") or "").strip()
        if not slug:
            continue
        cards.append({
            "name": str(area.get("name") or "Untitled Area"),
            "slug": slug,
            "short_description": str(area.get("short_description") or ""),
            "image_url": str(area.get("image_url") or ""),
            "property_count": property_counts.get(slug, 0),
            "href": f"/destinations/areas/{slug}",
        })

    return templates.TemplateResponse(
        "public/destinations.html",
        {
            "request": request,
            "title": "Bali Destinations | Bro Dewata",
            "description": "Browse Bali destination areas, curated places, and travel inspirations from Bro Dewata.",
            "hero_title": "Bali Destination Areas",
            "hero_subtitle": "Explore curated Bali destination areas and discover the best places across the island.",
            "areas": cards,
        },
    )


@router.get("/areas/{area_slug}", response_class=HTMLResponse)
async def destination_area(request: Request, area_slug: str):
    area = await get_collection("destination_areas").find_one(
        {"slug": area_slug, "is_published": True, "is_archived": {"$ne": True}}
    )
    if not area:
        return templates.TemplateResponse(
            "public/404.html",
            {
                "request": request,
                "title": "Destination area not found",
                "message": "We couldn’t find this destination area.",
            },
            status_code=404,
        )

    properties_col = get_collection("properties")
    query = {
        "area_slug": area_slug,
        "is_published": {"$ne": False},
        "hidden": {"$ne": True},
    }
    docs = await properties_col.find(query).to_list(length=5000)
    docs.sort(key=_home_sort_key, reverse=True)
    destinations = [_build_destination_card(prop, "destination") for prop in docs]

    area_name = str(area.get("name") or area_slug.replace("-", " ").title())
    seo_title = str(area.get("seo_title") or f"{area_name} Destinations | Bro Dewata")
    seo_description = str(area.get("seo_description") or area.get("short_description") or f"Discover curated destinations in {area_name} with Bro Dewata.")

    context = {
        "request": request,
        "title": seo_title,
        "description": seo_description,
        "hero_title": area_name,
        "hero_subtitle": str(area.get("short_description") or ""),
        "area": {
            "name": area_name,
            "slug": area_slug,
            "image_url": str(area.get("image_url") or ""),
            "property_count": len(destinations),
            "short_description": str(area.get("short_description") or ""),
        },
        "destinations": destinations,
    }

    return templates.TemplateResponse("public/destination_area.html", context)


@router.get("/{category_slug}", response_class=HTMLResponse)
async def category_landing(request: Request, category_slug: str, page: int = Query(1, ge=1)):
    """Render the public category landing page with server-side pagination (9 cards/page)."""
    properties_col = get_collection("properties")

    # Build mongo query
    if category_slug == "all":
        query = {
            "is_published": {"$ne": False},
            "hidden": {"$ne": True},
        }
        tipe_produk = "all"
    else:
        # Map slug (water-sport) -> tipe_produk (water_sport)
        tipe_produk = category_slug.replace("-", "_")
        query = {
            "tipe_produk": tipe_produk,
            "is_published": {"$ne": False},
            "hidden": {"$ne": True},
        }

    # Fetch all docs then sort (preserves existing sort logic)
    docs = await properties_col.find(query).to_list(length=5000)
    docs.sort(key=_home_sort_key, reverse=True)

    # Build all cards
    all_cards = []
    for prop in docs:
        address = prop.get("alamat") or {}
        images = prop.get("images") or []
        location = ", ".join(part for part in [address.get("kabupaten"), address.get("provinsi")] if part) or "Bali"

        description = prop.get("meta_data", {}).get("description")
        if not description:
            html_content = prop.get("konten_halaman_website") or ""
            text_content = html_content.replace("<p>", "").replace("</p>", "").replace("<b>", "").replace("</b>", "").replace("<br>", " ").strip()
            description = text_content[:150] + "..." if len(text_content) > 150 else text_content

        prop_slug = prop.get("slug") or ""
        prop_tipe = prop.get("tipe_produk") or tipe_produk
        prop_cat_slug = prop_tipe.replace("_", "-")
        card_href = f"/destinations/{prop_cat_slug}/{prop_slug}" if prop_slug else f"/destinations/{prop_cat_slug}"

        all_cards.append({
            "name": prop.get("nama_tempat") or prop_slug or "Untitled Destination",
            "slug": prop_slug,
            "category": _humanize_label(prop.get("tipe_produk")),
            "location": location,
            "description": description,
            "image": _image_url(images[0] if images else None),
            "href": card_href,
            "rating": _rating_from_property(prop),
        })

    # Pagination
    total_count = len(all_cards)
    total_pages = max(1, (total_count + PAGE_SIZE - 1) // PAGE_SIZE)
    page = min(page, total_pages)  # clamp to valid range
    start = (page - 1) * PAGE_SIZE
    destination_cards = all_cards[start : start + PAGE_SIZE]

    if category_slug == "all":
        hero = {"title": "All Destinations in Bali", "subtitle": "Browse all curated destinations and places across Bali."}
        category_label = "All"
    else:
        hero = HERO_CONTENT.get(category_slug, HERO_CONTENT["default"])
        category_label = _humanize_label(tipe_produk)

    # Build page URL helper
    def page_url(p: int) -> str:
        return f"/destinations/{category_slug}?page={p}"

    # Build visible page range (show max 5 page numbers around current)
    half = 2
    p_start = max(1, page - half)
    p_end = min(total_pages, page + half)
    if p_end - p_start < 4:
        if p_start == 1:
            p_end = min(total_pages, p_start + 4)
        else:
            p_start = max(1, p_end - 4)
    page_range = list(range(p_start, p_end + 1))

    context = {
        "request": request,
        "title": f"{hero['title']} | Bro Dewata",
        "description": f"Discover {category_label.lower()} destinations in Bali with Bro Dewata. {hero['subtitle']}",
        "hero_title": hero["title"],
        "hero_subtitle": hero["subtitle"],
        "category_slug": category_slug,
        "category_label": category_label,
        "destinations": destination_cards,
        # Pagination
        "total_count": total_count,
        "total_pages": total_pages,
        "current_page": page,
        "has_prev": page > 1,
        "has_next": page < total_pages,
        "prev_url": page_url(page - 1) if page > 1 else "#",
        "next_url": page_url(page + 1) if page < total_pages else "#",
        "page_range": page_range,
        "page_url_base": f"/destinations/{category_slug}?page=",
    }

    return templates.TemplateResponse("public/category.html", context)


@router.get("/{category_slug}/{property_slug}", response_class=HTMLResponse)
async def destination_detail(request: Request, category_slug: str, property_slug: str):
    """Render the destination detail page."""
    properties_col = get_collection("properties")
    doc = await properties_col.find_one({"slug": property_slug})
    
    if not doc:
        return templates.TemplateResponse("public/404.html", {
            "request": request,
            "title": "Destination not found",
            "message": "We couldn’t find this place."
        }, status_code=404)
        
    pricing_col = get_collection("pricing")
    pricing_docs = await pricing_col.find({
        "target.source": "properties", 
        "target.slug": property_slug
    }).to_list(length=100)
    
    doc_name = doc.get("nama_tempat") or doc.get("name") or doc.get("title") or property_slug.replace("-", " ").title()
    short_desc = doc.get("short_description") or doc.get("description") or ""
    description_meta = short_desc[:150] + "..." if len(short_desc) > 150 else short_desc
    if not description_meta:
        description_meta = f"Explore {doc_name} in Bali with Bro Dewata."
        
    pricing_info = pricing_docs[0] if pricing_docs else None
        
    # Check if enrichment is needed
    faqs = doc.get("faqs") or doc.get("faq") or []
    jalur_wisata = doc.get("jalur_wisata")
    konten_halaman_website = doc.get("konten_halaman_website")
    
    needs_enrichment = not (faqs and jalur_wisata and konten_halaman_website)
        
    context = {
        "request": request,
        "title": f"{doc_name} - Bro Dewata",
        "description": description_meta,
        "place": doc,
        "pricing_info": pricing_info,
        "category_slug": category_slug,
        "property_slug": property_slug,
        "place_name": doc_name,
        "_humanize_label": _humanize_label,
        "_image_url": _image_url,
        "google_maps_api_key": getattr(settings, 'GOOGLE_MAPS_API_KEY', ''),
        "needs_enrichment": needs_enrichment
    }
    
    return templates.TemplateResponse("public/destination_detail.html", context)


@router.post("/{property_slug}/enrich", response_class=JSONResponse)
async def enrich_destination_api(request: Request, property_slug: str):
    """Enrich destination data using Gemini API."""
    properties_col = get_collection("properties")
    doc = await properties_col.find_one({"slug": property_slug})
    
    if not doc:
        raise HTTPException(status_code=404, detail="Destination not found.")
        
    # Check if already complete
    faqs = doc.get("faqs") or doc.get("faq") or []
    jalur_wisata = doc.get("jalur_wisata")
    konten_halaman_website = doc.get("konten_halaman_website")
    
    if faqs and jalur_wisata and konten_halaman_website:
        return {
            "status": "already_enriched", 
            "faqs": faqs, 
            "jalur_wisata": jalur_wisata, 
            "konten_halaman_website": konten_halaman_website
        }
        
    api_key = (settings.GEMINI_API_KEY or settings.GENAI_API_KEY or "").strip()
    if not api_key:
        raise HTTPException(status_code=400, detail="Gemini API key is not configured.")
        
    place_name = doc.get("nama_tempat") or doc.get("name") or property_slug.replace("-", " ")
    location = doc.get("alamat", {}).get("alamat_lengkap") or "Bali, Indonesia"
    place_type = _humanize_label(doc.get("tipe_produk") or "Destination")
    short_desc = doc.get("short_description") or doc.get("description") or ""
    model = _gemini_model_name()
    
    prompt = f"""
    You are a professional tourism assistant for Bro Dewata in Bali.
    Please complete the data for the following tourist destination.

    Language requirements:
    - Write all generated content in English only.
    - Do not use Indonesian except for proper nouns, place names, addresses, and local terms if needed.

    HTML formatting requirements:
    - Do not use Markdown syntax such as **bold**, # headings, Markdown bullets, or code fences.
    - Use HTML tags for emphasis, especially <strong>...</strong> instead of **...**.
    - konten_halaman_website must be valid HTML using only <p>, <strong>, and <br> tags.
    - jalur_wisata must be an HTML fragment using only <strong> and <br> tags. Do not use <p>, <ol>, <ul>, or <li> for jalur_wisata because the page wrapper already handles that section.
    - faqs question and answer values must be plain English text without HTML or Markdown.

    Place Name: {place_name}
    Type: {place_type}
    Location: {location}
    Short Description: {short_desc}
    
    Your Tasks:
    1. Create a website content section in English describing this place (2-3 paragraphs, professional and appealing).
    2. Create 3-5 frequently asked questions and answers in English about this place.
    3. Create a suggested travel route or itinerary in English for visiting this place.
    
    Return ONLY valid JSON with this structure:
    {{
      "konten_halaman_website": "<p>...</p><p>...</p>",
      "faqs": [{{"question":"...", "answer":"..."}}],
      "jalur_wisata": "<strong>Arrival:</strong> ...<br><br><strong>Main Experience:</strong> ..."
    }}
    """
    
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                _gemini_generate_content_url(model),
                headers={
                    "Content-Type": "application/json",
                    "x-goog-api-key": api_key,
                },
                json={
                    "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                    "generationConfig": {"responseMimeType": "application/json"}
                }
            )
            if response.status_code >= 400:
                logger.warning(
                    "Gemini enrich failed destination=%s status=%s model=%s body=%s",
                    property_slug,
                    response.status_code,
                    model,
                    response.text[:500],
                )
                raise HTTPException(
                    status_code=502,
                    detail=f"Gemini enrichment failed with status {response.status_code}.",
                )

            result = response.json()
            parts = (
                result.get("candidates", [{}])[0]
                .get("content", {})
                .get("parts", [])
            )
            text = "".join(part.get("text", "") for part in parts).strip()
            if not text:
                raise ValueError("Gemini returned an empty response.")
            data = json.loads(text)
            
        update_data = {
            "konten_halaman_website": _normalize_ai_html(data.get("konten_halaman_website")),
            "faqs": data.get("faqs"),
            "jalur_wisata": _normalize_ai_html(data.get("jalur_wisata")),
            "content_language": "en",
            "updated_at": datetime.now(timezone.utc)
        }
        
        await properties_col.update_one({"_id": doc["_id"]}, {"$set": update_data})
        
        return {"status": "success", **update_data}
        
    except HTTPException:
        raise
    except Exception:
        logger.exception(
            "Failed to enrich destination %s using Gemini model %s",
            property_slug,
            model,
        )
        raise HTTPException(status_code=500, detail="Failed to enrich destination.")