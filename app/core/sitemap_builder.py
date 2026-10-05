"""Build the public sitemap.xml for Bro Dewata.

Includes:
- Core static pages
- Published airport-transfer destinations
- Published destination areas
- Category landing pages that have at least one high-quality destination
- Destination detail pages with rating >= 4.5 and reviews >= 30
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from app.core.config import settings
from app.core.database import get_collection

SITEMAP_MIN_RATING = 4.5
SITEMAP_MIN_REVIEWS = 30

# Core public pages that should always appear in the sitemap.
STATIC_PATHS = [
    "/",
    "/destinations/",
    "/packages",
    "/packages/custom",
    "/transportation",
    "/transportation/airport-transfer",
    "/transportation/private-drop-off",
    "/explore",
    "/explore-experience",
    "/why-choose-bro-dewata",
    "/terms-and-conditions",
]


def _to_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _to_int(value: Any, default: int = 0) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def _property_rating(doc: dict) -> float:
    source = doc.get("source") or {}
    for value in (doc.get("rating"), source.get("rating")):
        rating = _to_float(value, 0.0)
        if rating > 0:
            return rating
    return 0.0


def _property_reviews(doc: dict) -> int:
    source = doc.get("source") or {}
    for value in (
        doc.get("user_ratings_total"),
        doc.get("user_rating_count"),
        doc.get("reviews"),
        source.get("user_ratings_total"),
        source.get("user_rating_count"),
        source.get("reviews"),
    ):
        count = _to_int(value, 0)
        if count > 0:
            return count
    return 0


def _category_slug(tipe_produk: Any) -> str:
    raw = str(tipe_produk or "destination").strip().lower()
    return raw.replace("_", "-").replace(" ", "-") or "destination"


def _format_lastmod(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date().isoformat()
    text = str(value).strip()
    if not text:
        return None
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return dt.date().isoformat()
    except Exception:
        if len(text) >= 10 and text[4] == "-" and text[7] == "-":
            return text[:10]
    return None


def _url_entry(loc: str, lastmod: str | None = None) -> str:
    if lastmod:
        return f"  <url><loc>{loc}</loc><lastmod>{lastmod}</lastmod></url>"
    return f"  <url><loc>{loc}</loc></url>"


async def build_sitemap_xml() -> str:
    base_url = str(settings.BASE_URL or "https://brodewata.com").rstrip("/")
    entries: list[str] = []
    seen: set[str] = set()

    def add(path_or_url: str, lastmod: str | None = None) -> None:
        if path_or_url.startswith("http://") or path_or_url.startswith("https://"):
            loc = path_or_url.rstrip("/") or path_or_url
        else:
            path = path_or_url if path_or_url.startswith("/") else f"/{path_or_url}"
            loc = f"{base_url}{path}" if path != "/" else f"{base_url}/"
            if path != "/" and loc.endswith("/") and not path.endswith("/"):
                loc = loc.rstrip("/")
        if loc in seen:
            return
        seen.add(loc)
        entries.append(_url_entry(loc, lastmod))

    # 1) Static core pages
    for path in STATIC_PATHS:
        add(path)

    # 2) Airport transfer destinations (keep existing behaviour)
    airport_docs = await get_collection("airport_transfer_destinations").find(
        {"status": "published"},
        {"slug": 1, "updated_at": 1},
    ).sort("slug", 1).to_list(length=2000)
    for doc in airport_docs:
        slug = str(doc.get("slug") or "").strip()
        if not slug:
            continue
        add(
            f"/transportation/airport-transfer/{slug}",
            _format_lastmod(doc.get("updated_at")),
        )

    # 3) Destination areas
    area_docs = await get_collection("destination_areas").find(
        {"is_published": True, "is_archived": {"$ne": True}},
        {"slug": 1, "updated_at": 1, "name": 1},
    ).sort([("display_order", 1), ("name", 1)]).to_list(length=2000)
    for doc in area_docs:
        slug = str(doc.get("slug") or "").strip()
        if not slug:
            continue
        add(f"/destinations/areas/{slug}", _format_lastmod(doc.get("updated_at")))

    # 4 + 5) High-quality destination details + their categories
    property_docs = await get_collection("properties").find(
        {
            "is_published": {"$ne": False},
            "hidden": {"$ne": True},
            "slug": {"$type": "string", "$ne": ""},
        },
        {
            "slug": 1,
            "tipe_produk": 1,
            "category": 1,
            "rating": 1,
            "reviews": 1,
            "user_ratings_total": 1,
            "user_rating_count": 1,
            "source.rating": 1,
            "source.user_ratings_total": 1,
            "source.user_rating_count": 1,
            "updated_at": 1,
        },
    ).to_list(length=20000)

    categories: set[str] = set()
    detail_entries: list[tuple[str, str | None]] = []

    for doc in property_docs:
        rating = _property_rating(doc)
        reviews = _property_reviews(doc)
        if rating < SITEMAP_MIN_RATING or reviews < SITEMAP_MIN_REVIEWS:
            continue

        slug = str(doc.get("slug") or "").strip()
        if not slug:
            continue

        cat = _category_slug(doc.get("tipe_produk") or doc.get("category") or "destination")
        categories.add(cat)
        detail_entries.append(
            (f"/destinations/{cat}/{slug}", _format_lastmod(doc.get("updated_at")))
        )

    for cat in sorted(categories):
        add(f"/destinations/{cat}")

    # Stable-ish order: sort detail paths alphabetically
    for path, lastmod in sorted(detail_entries, key=lambda item: item[0]):
        add(path, lastmod)

    urlset = "\n".join(entries)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"{urlset}\n"
        "</urlset>\n"
    )
