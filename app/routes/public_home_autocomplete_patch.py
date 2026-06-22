from __future__ import annotations

import logging
import re
from typing import Any

from fastapi import Query, Request
from fastapi.responses import HTMLResponse, JSONResponse

from app.core.database import get_collection
from app.routes import admin_packages, public_explore_experience

logger = logging.getLogger(__name__)
router = admin_packages.router

AUTOCOMPLETE_LIMIT = 8
AUTOCOMPLETE_SCAN_LIMIT = 48
AUTOCOMPLETE_MIN_CHARS = 2


def _autocomplete_projection() -> dict[str, int]:
    return {
        "slug": 1,
        "nama_tempat": 1,
        "name": 1,
        "title": 1,
        "tipe_produk": 1,
        "alamat": 1,
        "cover_url": 1,
        "images": 1,
        "rating": 1,
        "user_ratings_total": 1,
        "user_rating_count": 1,
        "reviews": 1,
        "review_count": 1,
        "source.rating": 1,
        "source.user_ratings_total": 1,
        "source.user_rating_count": 1,
        "source.reviews": 1,
        "source.review_count": 1,
        "updated_at": 1,
        "created_at": 1,
    }


def _safe_location(doc: dict[str, Any]) -> str:
    address = doc.get("alamat") or {}
    if isinstance(address, dict):
        location = ", ".join(part for part in [address.get("kabupaten"), address.get("provinsi")] if part)
        return location or "Bali"
    if isinstance(address, str) and address.strip():
        return address.strip()
    return "Bali"


def _autocomplete_item_from_doc(doc: dict[str, Any], rating: float, reviews: int) -> dict[str, Any] | None:
    slug = str(doc.get("slug") or "").strip()
    category = str(doc.get("tipe_produk") or "").strip()
    category_slug = public_explore_experience._category_slug(category)

    if not slug or not category or category_slug in public_explore_experience.EXCLUDED_CATEGORY_SLUGS:
        return None

    image = public_explore_experience._image_url(public_explore_experience._cover_image(doc))
    if not image:
        return None

    return {
        "name": public_explore_experience._property_name(doc),
        "category": public_explore_experience._label(category, "Destination"),
        "category_slug": category_slug,
        "location": _safe_location(doc),
        "rating": round(rating, 1),
        "reviews": reviews,
        "image": image,
        "href": f"/destinations/{category_slug}/{slug}",
    }


async def _property_autocomplete_items(query: str, limit: int = AUTOCOMPLETE_LIMIT) -> list[dict[str, Any]]:
    term = " ".join((query or "").strip().split())
    if len(term) < AUTOCOMPLETE_MIN_CHARS:
        return []

    regex = {"$regex": re.escape(term), "$options": "i"}
    mongo_query = {
        "$and": [
            public_explore_experience._base_explore_query(),
            {
                "$or": [
                    {"nama_tempat": regex},
                    {"name": regex},
                    {"title": regex},
                    {"slug": regex},
                    {"tipe_produk": regex},
                    {"alamat.kabupaten": regex},
                    {"alamat.provinsi": regex},
                ]
            },
        ]
    }

    scan_limit = max(AUTOCOMPLETE_SCAN_LIMIT, limit * 6)

    try:
        cursor = (
            get_collection("properties")
            .find(mongo_query, _autocomplete_projection())
            .sort([("rating", -1), ("user_ratings_total", -1), ("updated_at", -1)])
            .limit(scan_limit)
        )
        try:
            cursor = cursor.max_time_ms(1200)
        except AttributeError:
            pass

        docs = await cursor.to_list(length=scan_limit)
    except Exception:
        logger.exception("Property autocomplete query failed")
        return []

    suggestions: list[dict[str, Any]] = []
    seen_hrefs: set[str] = set()

    for doc in docs:
        rating = public_explore_experience._property_rating(doc)
        reviews = public_explore_experience._property_review_count(doc)

        if rating < public_explore_experience.MIN_RATING or reviews < public_explore_experience.MIN_REVIEW_COUNT:
            continue

        item = _autocomplete_item_from_doc(doc, rating, reviews)
        if not item or item["href"] in seen_hrefs:
            continue

        seen_hrefs.add(item["href"])
        suggestions.append(item)

        if len(suggestions) >= limit:
            break

    suggestions.sort(key=lambda item: (item["rating"], item["reviews"], item["name"].lower()), reverse=True)
    return suggestions[:limit]


HOME_AUTOCOMPLETE_CSS = """
    .search-shell {
      position: relative;
      width: min(680px, 100%);
    }
    .search-shell .search-box { width: 100%; }
    .autocomplete-panel {
      position: absolute;
      left: 0;
      right: 0;
      top: calc(100% + 10px);
      z-index: 45;
      display: none;
      max-height: 360px;
      overflow-y: auto;
      border: 1px solid var(--border);
      border-radius: 20px;
      background: var(--card);
      box-shadow: 0 24px 58px -34px rgba(0, 0, 0, .55);
      padding: 8px;
    }
    .autocomplete-panel.open { display: grid; gap: 4px; }
    .autocomplete-item {
      display: flex;
      gap: 12px;
      align-items: center;
      width: 100%;
      border-radius: 16px;
      padding: 10px;
      text-align: left;
      transition: .16s;
    }
    .autocomplete-item:hover,
    .autocomplete-item:focus {
      background: var(--green-soft);
      outline: none;
    }
    .autocomplete-thumb {
      flex: 0 0 auto;
      width: 52px;
      height: 52px;
      border-radius: 14px;
      object-fit: cover;
      background: #e7e8e9;
    }
    .autocomplete-body { min-width: 0; flex: 1; }
    .autocomplete-title {
      margin: 0 0 4px;
      color: var(--text);
      font-size: 14px;
      font-weight: 800;
      line-height: 1.25;
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }
    .autocomplete-subtitle,
    .autocomplete-rating {
      margin: 0;
      color: var(--muted);
      font-size: 12px;
      line-height: 1.45;
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }
    .autocomplete-rating { color: var(--green-dark); font-weight: 800; }
    .autocomplete-state {
      padding: 16px;
      color: var(--muted);
      font-size: 13px;
      font-weight: 700;
      text-align: center;
    }
"""

HOME_AUTOCOMPLETE_FORM = """          <div class="search-shell" data-autocomplete-search>
            <form action="/explore-experience" method="get" class="search-box" autocomplete="off">
              <span class="material-symbols-outlined">search</span>
              <input id="home-search-input" name="q" aria-label="Search" placeholder="Search experiences, destinations, or tours" role="combobox" aria-autocomplete="list" aria-expanded="false" aria-controls="home-search-results">
              <button type="submit">Search</button>
            </form>
            <div id="home-search-results" class="autocomplete-panel" role="listbox" aria-label="Search suggestions"></div>
          </div>"""

HOME_AUTOCOMPLETE_SCRIPT = r"""
    // home-autocomplete-enhancement
    (function () {
      const root = document.querySelector("[data-autocomplete-search]");
      if (!root) return;

      const form = root.querySelector("form");
      const input = root.querySelector("input[name='q']");
      const panel = root.querySelector(".autocomplete-panel");
      const minChars = 2;
      let timer = null;
      let controller = null;
      let suggestions = [];

      function closePanel() {
        panel.classList.remove("open");
        input.setAttribute("aria-expanded", "false");
      }

      function showState(message) {
        panel.replaceChildren();
        const state = document.createElement("div");
        state.className = "autocomplete-state";
        state.textContent = message;
        panel.appendChild(state);
        panel.classList.add("open");
        input.setAttribute("aria-expanded", "true");
      }

      function buildSuggestion(item) {
        const link = document.createElement("a");
        link.className = "autocomplete-item";
        link.href = item.href;
        link.setAttribute("role", "option");

        if (item.image) {
          const img = document.createElement("img");
          img.className = "autocomplete-thumb";
          img.src = item.image;
          img.alt = "";
          img.loading = "lazy";
          img.onerror = () => img.remove();
          link.appendChild(img);
        }

        const body = document.createElement("div");
        body.className = "autocomplete-body";

        const title = document.createElement("p");
        title.className = "autocomplete-title";
        title.textContent = item.name || "Bali Destination";

        const subtitle = document.createElement("p");
        subtitle.className = "autocomplete-subtitle";
        subtitle.textContent = [item.category, item.location].filter(Boolean).join(" • ");

        const rating = document.createElement("p");
        rating.className = "autocomplete-rating";
        const reviewText = item.reviews ? `${item.reviews} reviews` : "Popular";
        rating.textContent = item.rating ? `★ ${Number(item.rating).toFixed(1)} · ${reviewText}` : reviewText;

        body.append(title, subtitle, rating);
        link.appendChild(body);
        return link;
      }

      function render(items) {
        suggestions = Array.isArray(items) ? items : [];
        panel.replaceChildren();

        if (!suggestions.length) {
          showState("No matching destinations yet.");
          return;
        }

        suggestions.forEach((item) => panel.appendChild(buildSuggestion(item)));
        panel.classList.add("open");
        input.setAttribute("aria-expanded", "true");
      }

      async function fetchSuggestions(query) {
        if (controller) controller.abort();
        controller = new AbortController();

        showState("Searching destinations...");

        try {
          const response = await fetch(`/api/properties/autocomplete?q=${encodeURIComponent(query)}`, {
            headers: { "Accept": "application/json" },
            signal: controller.signal,
          });

          if (!response.ok) throw new Error(`Autocomplete returned ${response.status}`);

          const payload = await response.json();
          render(payload.items || []);
        } catch (error) {
          if (error.name === "AbortError") return;
          console.warn("Autocomplete failed:", error);
          showState("Search is taking longer than expected.");
        }
      }

      input.addEventListener("input", () => {
        const query = input.value.trim();
        window.clearTimeout(timer);

        if (query.length < minChars) {
          suggestions = [];
          closePanel();
          return;
        }

        timer = window.setTimeout(() => fetchSuggestions(query), 280);
      });

      input.addEventListener("focus", () => {
        if (suggestions.length) {
          panel.classList.add("open");
          input.setAttribute("aria-expanded", "true");
        }
      });

      form.addEventListener("submit", (event) => {
        event.preventDefault();
        const query = input.value.trim();

        if (suggestions.length && suggestions[0].href) {
          window.location.href = suggestions[0].href;
          return;
        }

        window.location.href = query
          ? `/explore-experience?q=${encodeURIComponent(query)}`
          : "/explore-experience";
      });

      document.addEventListener("click", (event) => {
        if (!root.contains(event.target)) closePanel();
      });

      input.addEventListener("keydown", (event) => {
        if (event.key === "Escape") closePanel();
      });
    })();
"""


def _inject_home_autocomplete(html: str) -> str:
    original_form = """          <form action="/products/" method="get" class="search-box">
            <span class="material-symbols-outlined">search</span>
            <input name="category_id" value="all" type="hidden">
            <input aria-label="Search" placeholder="Search experiences, destinations, or tours">
            <button type="submit">Search</button>
          </form>"""

    if 'data-autocomplete-search' not in html:
        html = html.replace(original_form, HOME_AUTOCOMPLETE_FORM)

    if ".autocomplete-panel" not in html:
        html = html.replace(
            "\n    @media (prefers-reduced-motion: reduce) {",
            f"{HOME_AUTOCOMPLETE_CSS}\n    @media (prefers-reduced-motion: reduce) {{",
        )

    if "home-autocomplete-enhancement" not in html:
        html = html.replace("\n\n    (function () {", f"{HOME_AUTOCOMPLETE_SCRIPT}\n\n    (function () {{", 1)

    return html


@router.get("/api/properties/autocomplete", response_class=JSONResponse, tags=["Pages"])
async def property_autocomplete(q: str = Query("", min_length=0, max_length=80)):
    items = await _property_autocomplete_items(q, AUTOCOMPLETE_LIMIT)
    response = JSONResponse({"items": items})
    response.headers["Cache-Control"] = "no-store, max-age=0"
    response.headers["Pragma"] = "no-cache"
    return response


@router.get("/", response_class=HTMLResponse, tags=["Pages"])
async def home_autocomplete_patch(request: Request):
    response = await public_explore_experience.home_explore_button_patch(request)
    body = getattr(response, "body", b"")
    if not body:
        return response

    html = body.decode("utf-8") if isinstance(body, (bytes, bytearray)) else str(body)
    html = _inject_home_autocomplete(html)
    return HTMLResponse(content=html, status_code=response.status_code)


# Keep this homepage patch in front of the previously registered / handlers.
if router.routes:
    router.routes.insert(0, router.routes.pop())
