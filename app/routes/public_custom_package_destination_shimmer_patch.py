from __future__ import annotations

from fastapi import Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates

from app.core.config import settings
from app.core.database import get_collection
from app.routes import admin_packages
from app.routes.public_custom_package_routes import (
    CUSTOM_DESTINATION_PAGE_SIZE,
    _destination_categories,
    _tier_card,
    _tier_sort_key,
    _whatsapp_number,
)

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
  function esc(v){return String(v ?? '').replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));}
  function skeletonCard(){
    return '<article class="dest-card destination-skeleton-card" aria-hidden="true"><div class="dest-img destination-skeleton"></div><div class="dest-body"><div><div class="destination-skeleton destination-skeleton-line" style="width:74%;height:18px;margin-bottom:10px"></div><div class="destination-skeleton destination-skeleton-line" style="width:58%;margin-bottom:10px"></div><div class="destination-skeleton destination-skeleton-line" style="width:42%;margin-bottom:10px"></div><div class="ticket-meta destination-skeleton" style="width:118px;height:22px;border:0"></div></div><div class="dest-actions"><div class="destination-skeleton" style="width:100%;height:34px;border-radius:10px"></div></div></div></article>';
  }
  function tierSkeleton(){
    return '<article class="tier-card destination-skeleton-card" aria-hidden="true"><div class="tier-img destination-skeleton"></div><div class="destination-skeleton destination-skeleton-line" style="width:70%;height:18px;margin-bottom:10px"></div><div class="destination-skeleton destination-skeleton-line" style="width:95%;margin-bottom:10px"></div><div class="destination-skeleton destination-skeleton-line" style="width:55%;height:14px"></div></article>';
  }
  function showDestinationSkeleton(){
    const list = document.getElementById('destination-list');
    if(list) list.innerHTML = Array.from({length: count}, skeletonCard).join('');
    const info = document.getElementById('destination-page-info');
    if(info) info.textContent = 'Loading destinations...';
  }
  function showTierSkeleton(){
    const tierList = document.getElementById('tier-list');
    if(tierList) tierList.innerHTML = Array.from({length: 3}, tierSkeleton).join('');
  }
  function renderCategories(categories){
    const select = document.getElementById('category-filter');
    if(!select) return;
    select.innerHTML = '<option value="all">All Categories</option>' + (categories || []).map(category => `<option value="${esc(category.key)}">${esc(category.label)}</option>`).join('');
  }
  function renderTiers(tiers){
    const tierList = document.getElementById('tier-list');
    if(!tierList) return;
    if(!tiers || !tiers.length){
      tierList.innerHTML = '<div class="empty-state">Transport tiers are loading. Please refresh if this takes too long.</div>';
      return;
    }
    tierList.innerHTML = tiers.map((tier, index) => `<article class="tier-card ${index === 0 ? 'active' : ''}" data-tier="${esc(tier.id)}" data-price="${Number(tier.price_10h || 0)}"><div class="tier-img"><img src="${esc(tier.cover_url)}" alt="${esc(tier.label)}" loading="lazy"></div><h3>${esc(tier.label)}</h3><p>${esc(tier.description)}</p><div class="tier-price">${esc(tier.price_10h_text)} / 10h</div></article>`).join('');
    try{
      if(typeof state !== 'undefined' && tiers[0]?.id){
        state.vehicle_tier = tiers[0].id;
        if(typeof renderSummary === 'function') renderSummary();
      }
    }catch(_error){}
  }
  async function loadShellData(){
    showTierSkeleton();
    try{
      const res = await fetch('/api/packages/custom/shell-data', {headers:{'Accept':'application/json','X-Requested-With':'fetch'}});
      if(!res.ok) throw new Error(`Shell data failed: ${res.status}`);
      const data = await res.json();
      renderCategories(data.categories || []);
      renderTiers(data.tiers || []);
    }catch(error){
      console.warn('Failed to load custom package shell data', error);
    }
  }
  function bootDestinationLoading(){
    showDestinationSkeleton();
    loadShellData();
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
async def custom_package_builder_static_shell(request: Request):
    context = {
        "request": request,
        "title": "Custom Bali Package Builder | Bro Dewata",
        "description": "Build a custom Bali itinerary with your own destinations, private transport, and route estimate.",
        "destinations": [],
        "destination_pagination": _DESTINATION_PAGINATION_LOADING,
        "categories": [],
        "tiers": [],
        "mapbox_access_token": settings.MAPBOX_ACCESS_TOKEN,
        "google_maps_api_key": settings.GOOGLE_MAPS_API_KEY,
        "whatsapp_number": _whatsapp_number(),
    }
    html = templates.env.get_template("public/custom_package_builder.html").render(context)
    return HTMLResponse(content=_inject_destination_shimmer(html))


@router.get("/api/packages/custom/shell-data", response_class=JSONResponse, tags=["Public Custom Package"])
async def custom_package_shell_data():
    tiers = await get_collection("master_tiers").find({"is_active": {"$ne": False}}).to_list(length=80)
    tiers.sort(key=_tier_sort_key)
    return JSONResponse({
        "categories": await _destination_categories(),
        "tiers": [_tier_card(tier) for tier in tiers],
    })


# Ensure this lightweight shell route runs before the original /packages/custom route.
if router.routes:
    shell_data_route = router.routes.pop()
    shell_route = router.routes.pop()
    router.routes.insert(0, shell_route)
    router.routes.insert(1, shell_data_route)
