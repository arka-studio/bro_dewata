from __future__ import annotations

from typing import Any

from fastapi import Query, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app.core.config import settings
from app.core.database import get_collection
from app.routes import admin_products

router = admin_products.router

templates = Jinja2Templates(directory="app/templates")
templates.env.globals["BASE_URL"] = settings.BASE_URL

DEFAULT_TRANSPORT_HERO = "/static/uploads/units/tier-luxury-e39e56.webp"

FALLBACK_TIER_CARDS = [
    {
        "id": "standart",
        "label": "Standard MPV",
        "description": "Efficient option for small groups and everyday Bali routes.",
        "cover_url": "/static/uploads/units/tier-standart-b04bf6.webp",
        "price_label": "Starts from IDR 450,000",
        "cta_label": "Calculate route first",
        "cta_href": "/transportation/private-drop-off",
    },
    {
        "id": "premium",
        "label": "Premium Van",
        "description": "Comfortable tier for families, groups, and luggage-heavy trips.",
        "cover_url": "/static/uploads/units/tier-premium-4c4d94.webp",
        "price_label": "Starts from IDR 1,200,000",
        "cta_label": "Check airport route",
        "cta_href": "/transportation/airport-transfer",
    },
    {
        "id": "luxury",
        "label": "Luxury SUV",
        "description": "Higher comfort for premium airport transfers and executive trips.",
        "cover_url": DEFAULT_TRANSPORT_HERO,
        "price_label": "Starts from IDR 2,500,000",
        "cta_label": "Check availability",
        "cta_href": "/transportation/airport-transfer",
    },
    {
        "id": "minibus",
        "label": "Minibus",
        "description": "Roomier option for larger groups, family trips, and luggage-heavy routes.",
        "cover_url": "/static/uploads/units/tier-minibus-0fb691.webp",
        "price_label": "On request",
        "cta_label": "Plan group route",
        "cta_href": "/transportation/private-drop-off",
    },
]


def _normalize_image_url(value: str | None, fallback: str = DEFAULT_TRANSPORT_HERO) -> str:
    clean = str(value or "").strip()
    if not clean:
        return fallback
    if "tier-standard-6a0955.webp" in clean:
        clean = "static/uploads/units/tier-standart-b04bf6.webp"
    if clean.startswith(("http://", "https://", "/")):
        return clean
    return f"/{clean}"


def _slug(value: Any) -> str:
    slug = str(value or "").strip().lower()
    return "standart" if slug == "standard" else slug


def _tier_card_from_doc(doc: dict[str, Any]) -> dict[str, Any]:
    tier_id = str(doc.get("id") or doc.get("id_slug") or doc.get("slug") or "").strip()
    label = str(doc.get("label") or doc.get("name") or tier_id or "Transport Tier").strip()
    pricing = doc.get("pricing") or {}
    min_charge = pricing.get("min_charge") or pricing.get("base_price")
    price_label = "On request"
    if min_charge:
        try:
            price_label = f"Starts from IDR {float(min_charge):,.0f}"
        except (TypeError, ValueError):
            price_label = f"Starts from {min_charge}"
    return {
        "id": tier_id,
        "label": label,
        "description": str(doc.get("description") or "Private Bali transport tier.").strip(),
        "cover_url": _normalize_image_url(doc.get("cover_url")),
        "price_label": price_label,
        "cta_label": "Calculate route first",
        "cta_href": "/transportation/private-drop-off",
    }


async def _load_transport_tier_cards() -> list[dict[str, Any]]:
    try:
        docs = await get_collection("master_tiers").find({"is_active": {"$ne": False}}).to_list(length=20)
    except Exception:
        docs = []
    cards = [_tier_card_from_doc(doc) for doc in docs if doc.get("id") or doc.get("id_slug") or doc.get("slug")]
    if not cards:
        return FALLBACK_TIER_CARDS

    existing_slugs = {_slug(card.get("id")) for card in cards}
    for fallback_card in FALLBACK_TIER_CARDS:
        if _slug(fallback_card.get("id")) not in existing_slugs:
            cards.append(fallback_card)
            existing_slugs.add(_slug(fallback_card.get("id")))

    seen = set()
    ordered = []
    preferred_order = ["standart", "standard", "premium", "luxury", "minibus"]
    for preferred in preferred_order:
        for card in cards:
            if _slug(card["id"]) == preferred and card["id"] not in seen:
                ordered.append(card)
                seen.add(card["id"])
    for card in cards:
        if card["id"] not in seen:
            ordered.append(card)
            seen.add(card["id"])
    return ordered


def _active_tier_from_cards(cards: list[dict[str, Any]], tier: str | None) -> dict[str, Any]:
    requested = _slug(tier)
    if requested:
        for card in cards:
            if _slug(card.get("id")) == requested:
                return card
        for card in cards:
            if requested in {_slug(card.get("label")), _slug(str(card.get("label", "")).replace(" ", "-"))}:
                return card
    for card in cards:
        if _slug(card.get("id")) == "luxury":
            return card
    return {**FALLBACK_TIER_CARDS[2], "cover_url": DEFAULT_TRANSPORT_HERO}


@router.get("/transportation", response_class=HTMLResponse, tags=["Transportation"])
async def transportation_page(request: Request, tier: str | None = Query(None)):
    tier_cards = await _load_transport_tier_cards()
    active_tier = _active_tier_from_cards(tier_cards, tier)
    return templates.TemplateResponse(
        "public/transportation.html",
        {
            "request": request,
            "title": "Bali Transportation, Car Rental & Transfer | Bro Dewata",
            "description": "Explore Bro Dewata transportation services in Bali, including airport transfer, private drop-off, and rental options.",
            "tier_cards": tier_cards,
            "active_tier": active_tier,
            "active_tier_id": active_tier.get("id"),
            "active_tier_cover_url": _normalize_image_url(active_tier.get("cover_url"), DEFAULT_TRANSPORT_HERO),
            "fallback_hero_url": DEFAULT_TRANSPORT_HERO,
        },
    )
