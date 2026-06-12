from fastapi import APIRouter, Request, Query
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
import logging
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

PAGE_SIZE = 9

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
            "rating": "4.8",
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
        "google_maps_api_key": getattr(settings, 'GOOGLE_MAPS_API_KEY', '')
    }
    
    return templates.TemplateResponse("public/destination_detail.html", context)
