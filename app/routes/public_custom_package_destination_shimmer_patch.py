from __future__ import annotations

from fastapi import Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app.core.config import settings
from app.routes import admin_packages
from app.routes.public_custom_package_routes import (
    CUSTOM_DESTINATION_PAGE_SIZE,
    _destination_categories,
    _tier_card,
    _tier_sort_key,
    _whatsapp_number,
)
from app.core.database import get_collection

router = admin_packages.router
templates = Jinja2Templates(directory="app/templates")
templates.env.globals["BASE_URL"] = settings.BASE_URL


_DESTINATION_PAGINATION_LOADING = {
    "page": 1,
    "per_page": CUSTOM_DESTINATION_PAGE_SIZE,
    "total": 0,
    "total_pages": 1,
    "has_next": False,
    "has_prev": False,
    "showing": 0,
}

_DESTINATION_SHIMMER_CSS = """
<style id="custom-destination-shimmer-css">
  .destination-skeleton-card{pointer-events:none;}
  .destination-skeleton{position:relative;overflow:hidden;background:#edf1f3;}
  .destination-skeleton::after{content:"";position:absolute;inset:0;transform:translateX(-100%);background:linear-gradient(90deg,transparent,#f8fafb,transparent);animation:destination-shimmer 1.35s infinite;}
  .destination-skeleton-line{height:12px;border-radius:999px;}
  @keyframes destination-shimmer{100%{transform:translateX(100%);}}
  @media(prefers-reduced-motion:reduce){.destination-skeleton::after{animation:none;}}
</style>
"""

_DESTINATION_SHIMMER_SCRIPT = """
<script id="custom-destination-shimmer-loader">
(function(){
  const count = 10;
  function skeletonCard(){
    return '<article class="dest-card destination-skeleton-card" aria-hidden="true"><div class="dest-img destination-skeleton"></div><div class="dest-body"><div><div class="destination-skeleton destination-skeleton-line" style="width:74%;height:18px;margin-bottom:10px"></div><div class="destination-skeleton destination-skeleton-line" style="width:58%;margin-bottom:10px"></div><div class="destination-skeleton destination-skeleton-line" style="width:42%;margin-bottom:10px"></div><div class="ticket-meta destination-skeleton" style="width:118px;height:22px;border:0"></div></div><div class="dest-actions"><div class="destination-skeleton" style="width:100%;height:34px;border-radius:10px"></div></div></div></article>';
  }
  function showDestinationSkeleton(){
    const list = document.getElementById('destination-list');
    if(!list) return;
    list.innerHTML = Array.from({length: count}, skeletonCard).join('');
    const info = document.getElementById('destination-page-info');
    if(info) info.textContent = 'Loading destinations...';
  }
  function bootDestinationLoading(){
    showDestinationSkeleton();
    if(typeof loadDestinations === 'function'){
      loadDestinations({page:1, append:false});
    }
  }
  if(document.readyState === 'loading'){
    document.addEventListener('DOMContentLoaded', bootDestinationLoading, {once:true});
  }else{
    bootDestinationLoading();
  }
})();
</script>
"""


def _inject_destination_shimmer(html: str) -> str:
    if "custom-destination-shimmer-css" not in html:
        html = html.replace("</head>", f"{_DESTINATION_SHIMMER_CSS}\n</head>")
    if "custom-destination-shimmer-loader" not in html:
        html = html.replace("</body>", f"{_DESTINATION_SHIMMER_SCRIPT}\n</body>")
    return html


@router.get("/packages/custom", response_class=HTMLResponse, tags=["Public Custom Package"])
async def custom_package_builder_page_with_destination_shimmer(request: Request):
    tiers = await get_collection("master_tiers").find({"is_active": {"$ne": False}}).to_list(length=80)
    tiers.sort(key=_tier_sort_key)
    tier_cards = [_tier_card(tier) for tier in tiers]
    categories = await _destination_categories()

    context = {
        "request": request,
        "title": "Custom Bali Package Builder | Bro Dewata",
        "description": "Build a custom Bali itinerary with your own destinations, private transport, and route estimate.",
        "destinations": [],
        "destination_pagination": _DESTINATION_PAGINATION_LOADING,
        "categories": categories,
        "tiers": tier_cards,
        "mapbox_access_token": settings.MAPBOX_ACCESS_TOKEN,
        "whatsapp_number": _whatsapp_number(),
    }
    html = templates.env.get_template("public/custom_package_builder.html").render(context)
    return HTMLResponse(content=_inject_destination_shimmer(html))


# Ensure this lightweight shell route runs before the original /packages/custom route.
if router.routes:
    router.routes.insert(0, router.routes.pop())
