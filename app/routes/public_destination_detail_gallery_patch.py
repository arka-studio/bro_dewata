from __future__ import annotations

import copy
import json
import re
from html import escape
from typing import Any

from fastapi import Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates

from app.core.config import settings
from app.core.database import get_collection
from app.routes import public_destinations
from app.routes.product_factory import _humanize_label, _image_url
from app.services.property_enrichment_service import (
    FIELD_CONTENT,
    FIELD_FAQS,
    FIELD_HIGHLIGHTS,
    FIELD_ROUTE,
    enrich_missing_property_fields,
    get_missing_enrichment_fields,
    get_property_enrichment_status,
)

router = public_destinations.router
templates = Jinja2Templates(directory="app/templates")
templates.env.globals["BASE_URL"] = settings.BASE_URL

_GALLERY_STYLE = """
<style id="destination-detail-gallery-refactor-css">
  .bd-detail-gallery-main img,
  .bd-detail-gallery-thumb img { width: 100%; height: 100%; object-fit: cover; display: block; }
  .bd-detail-gallery-thumb { border: 0; padding: 0; background: transparent; cursor: pointer; overflow: hidden; border-radius: 0; position: relative; }
  .bd-detail-gallery-thumb::after { content: ""; position: absolute; inset: 0; border: 3px solid transparent; transition: border-color .18s ease; pointer-events: none; }
  .bd-detail-gallery-thumb.is-active::after { border-color: #00b14f; }
  .bd-detail-gallery-thumb:hover::after { border-color: rgba(0,177,79,.55); }
  .bd-enrichment-skeleton { display: grid; gap: 12px; }
  .bd-enrichment-line { height: 14px; border-radius: 999px; background: linear-gradient(90deg,#e5e7eb 25%,#f3f4f6 50%,#e5e7eb 75%); background-size: 200% 100%; animation: bd-enrichment-pulse 1.4s infinite; }
  .bd-enrichment-line:nth-child(2) { width: 88%; }
  .bd-enrichment-line:nth-child(3) { width: 72%; }
  .bd-enrichment-line:nth-child(4) { width: 82%; }
  .bd-enrichment-banner { display: flex; align-items: center; gap: 14px; border: 1px solid #d1fae5; background: #f0fdf4; border-radius: 16px; padding: 14px 16px; color: #166534; }
  .bd-enrichment-spinner { width: 20px; height: 20px; border: 2px solid #bbf7d0; border-top-color: #00b14f; border-radius: 999px; animation: bd-enrichment-spin .8s linear infinite; flex: 0 0 auto; }
  .bd-enrichment-fallback { border: 1px solid #e5e7eb; background: #f9fafb; border-radius: 14px; padding: 16px; color: #6b7280; font-size: 14px; line-height: 1.6; }
  @keyframes bd-enrichment-pulse { 0% { background-position: 200% 0; } 100% { background-position: -200% 0; } }
  @keyframes bd-enrichment-spin { to { transform: rotate(360deg); } }
  @media (max-width: 767px) {
    .bd-detail-gallery-mobile-strip { display: flex; gap: 10px; overflow-x: auto; padding-top: 12px; scrollbar-width: none; }
    .bd-detail-gallery-mobile-strip::-webkit-scrollbar { display: none; }
    .bd-detail-gallery-mobile-strip .bd-detail-gallery-thumb { width: 86px; height: 64px; flex: 0 0 auto; border-radius: 12px; }
  }
</style>
"""

_GALLERY_SCRIPT_TEMPLATE = """
<script id="destination-detail-gallery-refactor-js">
(function(){
  const images = __IMAGES_JSON__;
  const placeName = __PLACE_JSON__;
  if(!images.length) return;

  function esc(value){
    return String(value || '').replace(/[&<>"']/g, function(ch){
      return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch];
    });
  }

  function setMainImage(src, index){
    const mainImg = document.getElementById('bd-gallery-main-image');
    if(mainImg) mainImg.src = src;
    document.querySelectorAll('[data-bd-gallery-index]').forEach(function(btn){
      btn.classList.toggle('is-active', Number(btn.dataset.bdGalleryIndex) === index);
    });
  }

  function thumbButton(src, index){
    return '<button type="button" class="bd-detail-gallery-thumb" data-bd-gallery-index="' + index + '" data-bd-gallery-src="' + esc(src) + '" aria-label="View image ' + (index + 1) + ' of ' + esc(placeName) + '"><img src="' + esc(src) + '" alt="' + esc(placeName) + ' image ' + (index + 1) + '" loading="lazy"></button>';
  }

  const hasThumbs = images.length > 1;
  const desktopThumbs = images.slice(1).map(function(src, offset){ return thumbButton(src, offset + 1); }).join('');
  const mobileThumbs = images.map(function(src, index){ return thumbButton(src, index); }).join('');
  const mainCol = hasThumbs ? 'md:col-span-3' : 'md:col-span-4';
  const galleryHtml = '<div class="bd-detail-gallery grid grid-cols-1 md:grid-cols-4 grid-rows-2 gap-4 h-[400px] md:h-[500px] mb-10 rounded-xl overflow-hidden">' +
    '<div class="bd-detail-gallery-main ' + mainCol + ' row-span-2 relative overflow-hidden bg-surface-container">' +
      '<img id="bd-gallery-main-image" alt="' + esc(placeName) + '" src="' + esc(images[0]) + '">' +
    '</div>' +
    (hasThumbs ? '<div class="hidden md:grid gap-4 h-full row-span-2" style="grid-template-rows: repeat(' + Math.min(images.length - 1, 4) + ', minmax(0, 1fr));">' + desktopThumbs + '</div>' : '') +
  '</div>' +
  (hasThumbs ? '<div class="bd-detail-gallery-mobile-strip md:hidden mb-10">' + mobileThumbs + '</div>' : '');

  const main = document.querySelector('main');
  const breadcrumb = main ? main.querySelector('.flex.items-center.gap-2.mb-6.text-sm.text-secondary') : null;
  if(!breadcrumb) return;
  const oldGallery = breadcrumb.nextElementSibling;
  if(oldGallery && !oldGallery.classList.contains('bd-enrichment-banner')) {
    const wrapper = document.createElement('div');
    wrapper.innerHTML = galleryHtml;
    const first = wrapper.firstElementChild;
    const second = first ? first.nextElementSibling : null;
    oldGallery.replaceWith(first);
    if(second && first) first.insertAdjacentElement('afterend', second);
  } else if(oldGallery) {
    const oldGalleryAfterBanner = oldGallery.nextElementSibling;
    if(oldGalleryAfterBanner) {
      const wrapper = document.createElement('div');
      wrapper.innerHTML = galleryHtml;
      const first = wrapper.firstElementChild;
      const second = first ? first.nextElementSibling : null;
      oldGalleryAfterBanner.replaceWith(first);
      if(second && first) first.insertAdjacentElement('afterend', second);
    }
  }

  document.querySelectorAll('[data-bd-gallery-src]').forEach(function(btn){
    btn.addEventListener('click', function(){
      setMainImage(btn.dataset.bdGallerySrc, Number(btn.dataset.bdGalleryIndex));
    });
  });
})();
</script>
"""

_ENRICHMENT_SCRIPT_TEMPLATE = """
<script id="destination-detail-enrichment-js">
(function(){
  const slug = __SLUG_JSON__;
  const enrichUrl = '/destinations/' + encodeURIComponent(slug) + '/enrich';
  const statusUrl = '/destinations/enrichment/' + encodeURIComponent(slug) + '/status';
  let pollCount = 0;
  const maxPolls = 75;

  function fallback(){
    const message = 'Detailed information for this destination is being prepared. Please check again shortly.';
    document.querySelectorAll('[data-bd-enrichment-skeleton]').forEach(function(node){
      node.innerHTML = '<div class="bd-enrichment-fallback">' + message + '</div>';
    });
    const banner = document.getElementById('destination-enrichment-status');
    if(banner) banner.innerHTML = '<div class="bd-enrichment-fallback" style="width:100%">' + message + '</div>';
  }

  function reloadCompleted(payload){
    if(payload && (payload.status === 'completed' || payload.status === 'partial')){
      window.location.reload();
      return true;
    }
    return false;
  }

  async function poll(){
    if(pollCount >= maxPolls){ fallback(); return; }
    pollCount += 1;
    try {
      const response = await fetch(statusUrl, {headers:{'Accept':'application/json'}, cache:'no-store'});
      const payload = await response.json();
      if(reloadCompleted(payload)) return;
      if(payload.status === 'failed' || payload.status === 'not_found'){ fallback(); return; }
      window.setTimeout(poll, 2000);
    } catch (_error) {
      window.setTimeout(poll, 2500);
    }
  }

  async function start(){
    try {
      const response = await fetch(enrichUrl, {
        method: 'POST',
        headers: {'Accept':'application/json'},
        credentials: 'same-origin',
        cache: 'no-store'
      });
      const payload = await response.json();
      if(reloadCompleted(payload)) return;
      if(payload.status === 'processing' || payload.status === 'pending'){
        window.setTimeout(poll, 1500);
        return;
      }
      fallback();
    } catch (_error) {
      fallback();
    }
  }

  if(document.readyState === 'loading'){
    document.addEventListener('DOMContentLoaded', start, {once:true});
  } else {
    start();
  }
})();
</script>
"""


def _gallery_images(place: dict[str, Any]) -> list[str]:
    raw_images = place.get("images") or []
    if not isinstance(raw_images, list):
        raw_images = []

    candidates: list[str] = []
    for image in raw_images:
        value = ""
        if isinstance(image, str):
            value = image.strip()
        elif isinstance(image, dict):
            value = str(image.get("url") or image.get("src") or image.get("image_url") or "").strip()
        if value and value not in candidates:
            candidates.append(value)

    cover = str(place.get("cover_url") or "").strip()
    if cover and cover not in candidates:
        candidates.insert(0, cover)

    return [_image_url(image) for image in candidates[:5] if image]


def _all_images(place: dict[str, Any]) -> list[str]:
    raw_images = place.get("images") or []
    result: list[str] = []
    if isinstance(raw_images, list):
        for item in raw_images:
            value = item if isinstance(item, str) else (item or {}).get("url") if isinstance(item, dict) else ""
            value = str(value or "").strip()
            if value and value not in result:
                result.append(_image_url(value))
    cover = str(place.get("cover_url") or "").strip()
    cover_url = _image_url(cover) if cover else ""
    if cover_url and cover_url not in result:
        result.insert(0, cover_url)
    return result


def _coordinates(place: dict[str, Any]) -> tuple[float, float] | None:
    for value in (place.get("location"), place.get("koordinat"), place.get("coordinates")):
        coords = value.get("coordinates") if isinstance(value, dict) else value
        if not isinstance(coords, (list, tuple)) or len(coords) < 2:
            continue
        try:
            longitude = float(coords[0])
            latitude = float(coords[1])
        except (TypeError, ValueError):
            continue
        return latitude, longitude
    return None


def _seo_values(place: dict[str, Any], place_name: str) -> tuple[str, str]:
    meta = place.get("meta_data") if isinstance(place.get("meta_data"), dict) else {}
    title = str(meta.get("title") or "").strip() or f"{place_name} | Bro Dewata"
    description = str(meta.get("description") or place.get("short_description") or place.get("description") or "").strip()
    if not description:
        address = place.get("alamat") if isinstance(place.get("alamat"), dict) else {}
        location = address.get("kabupaten") or address.get("provinsi") or "Bali"
        description = f"Discover {place_name} in {location}. View photos, location, ratings, and plan your Bali journey with Bro Dewata."
    return title, description[:165]


def _destination_jsonld(
    place: dict[str, Any],
    place_name: str,
    description: str,
    canonical_url: str,
    category_slug: str,
) -> dict[str, Any]:
    address = place.get("alamat") if isinstance(place.get("alamat"), dict) else {}
    source = place.get("source") if isinstance(place.get("source"), dict) else {}
    destination: dict[str, Any] = {
        "@type": "TouristAttraction",
        "@id": f"{canonical_url}#destination",
        "name": place_name,
        "description": description,
        "url": canonical_url,
        "image": _all_images(place),
        "address": {
            "@type": "PostalAddress",
            "streetAddress": address.get("alamat_lengkap") or address.get("detail_jalan") or "",
            "addressLocality": address.get("kecamatan") or address.get("kabupaten") or "",
            "addressRegion": address.get("provinsi") or "Bali",
            "postalCode": address.get("kode_pos") or "",
            "addressCountry": "ID",
        },
    }
    destination["address"] = {key: value for key, value in destination["address"].items() if value}

    coords = _coordinates(place)
    if coords:
        destination["geo"] = {
            "@type": "GeoCoordinates",
            "latitude": coords[0],
            "longitude": coords[1],
        }

    google_maps_url = str(source.get("google_maps_url") or "").strip()
    if google_maps_url:
        destination["sameAs"] = [google_maps_url]

    graph: list[dict[str, Any]] = [destination]
    graph.append(
        {
            "@type": "BreadcrumbList",
            "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "Home", "item": canonical_url.split("/destinations/", 1)[0] + "/"},
                {
                    "@type": "ListItem",
                    "position": 2,
                    "name": _humanize_label(category_slug),
                    "item": canonical_url.rsplit("/", 1)[0],
                },
                {"@type": "ListItem", "position": 3, "name": place_name, "item": canonical_url},
            ],
        }
    )

    faqs = place.get("faqs") or place.get("faq") or []
    faq_entities = []
    if isinstance(faqs, list):
        for faq in faqs:
            if not isinstance(faq, dict):
                continue
            question = str(faq.get("question") or faq.get("q") or "").strip()
            answer = str(faq.get("answer") or faq.get("a") or "").strip()
            if question and answer:
                faq_entities.append(
                    {
                        "@type": "Question",
                        "name": question,
                        "acceptedAnswer": {"@type": "Answer", "text": answer},
                    }
                )
    if faq_entities:
        graph.append({"@type": "FAQPage", "mainEntity": faq_entities})

    return {"@context": "https://schema.org", "@graph": graph}


def _head_markup(
    title: str,
    description: str,
    canonical_url: str,
    image_url: str,
    jsonld: dict[str, Any] | None,
) -> str:
    tags = [
        f'<link rel="canonical" href="{escape(canonical_url, quote=True)}">',
        '<meta name="robots" content="index,follow">',
        '<meta property="og:type" content="website">',
        f'<meta property="og:title" content="{escape(title, quote=True)}">',
        f'<meta property="og:description" content="{escape(description, quote=True)}">',
        f'<meta property="og:url" content="{escape(canonical_url, quote=True)}">',
        '<meta name="twitter:card" content="summary_large_image">',
        f'<meta name="twitter:title" content="{escape(title, quote=True)}">',
        f'<meta name="twitter:description" content="{escape(description, quote=True)}">',
    ]
    if image_url:
        escaped_image = escape(image_url, quote=True)
        tags.extend(
            [
                f'<meta property="og:image" content="{escaped_image}">',
                f'<meta name="twitter:image" content="{escaped_image}">',
            ]
        )
    if jsonld:
        payload = json.dumps(jsonld, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
        tags.append(f'<script type="application/ld+json">{payload}</script>')
    return "\n".join(tags)


def _skeleton_markup(label: str, lines: int = 4) -> str:
    line_html = "".join('<div class="bd-enrichment-line"></div>' for _ in range(lines))
    return (
        f'<div data-bd-enrichment-skeleton="{escape(label, quote=True)}" class="bd-enrichment-skeleton" '
        f'aria-label="Preparing {escape(label, quote=True)}">{line_html}</div>'
    )


def _replace_container_content(html: str, container_id: str, replacement: str) -> str:
    pattern = re.compile(
        rf'(<div id="{re.escape(container_id)}"[^>]*>)(.*?)(</div>\s*</section>)',
        flags=re.DOTALL,
    )
    return pattern.sub(lambda match: f"{match.group(1)}{replacement}{match.group(3)}", html, count=1)


def _inject_missing_section_skeletons(html: str, missing_fields: list[str]) -> str:
    missing = set(missing_fields)
    if FIELD_CONTENT in missing:
        html = _replace_container_content(html, "konten-halaman-website", _skeleton_markup("destination overview", 5))
    if FIELD_ROUTE in missing:
        html = _replace_container_content(html, "jalur-wisata", _skeleton_markup("travel route", 4))
    if FIELD_FAQS in missing:
        html = _replace_container_content(html, "faq-container", _skeleton_markup("frequently asked questions", 4))
    if FIELD_HIGHLIGHTS in missing:
        pattern = re.compile(r'(<h2[^>]*>Highlights</h2>\s*)<ul class="space-y-4 text-secondary">.*?</ul>', flags=re.DOTALL)
        html = pattern.sub(lambda match: f'{match.group(1)}{_skeleton_markup("destination highlights", 4)}', html, count=1)
    return html


def _inject_enrichment_banner(html: str) -> str:
    banner = (
        '<div id="destination-enrichment-status" class="bd-enrichment-banner mb-6" role="status">'
        '<span class="bd-enrichment-spinner" aria-hidden="true"></span>'
        '<div><strong class="block text-sm">Preparing destination details</strong>'
        '<span class="text-xs">This happens once. Future visits will load the completed page immediately.</span></div>'
        '</div>'
    )
    breadcrumb_end = re.compile(r'(</div>\s*)(<!-- Hero Gallery -->)', flags=re.DOTALL)
    return breadcrumb_end.sub(lambda match: f"{match.group(1)}{banner}\n{match.group(2)}", html, count=1)


def _inject_detail_html(
    html: str,
    place: dict[str, Any],
    place_name: str,
    missing_fields: list[str],
    head_markup: str,
) -> str:
    html = html.replace("Generating content with AI...", "Preparing destination details...")
    html = html.replace("</head>", f"{_GALLERY_STYLE}\n{head_markup}\n</head>", 1)
    html = _inject_missing_section_skeletons(html, missing_fields)
    if missing_fields:
        html = _inject_enrichment_banner(html)

    images = _gallery_images(place)
    gallery_script = _GALLERY_SCRIPT_TEMPLATE.replace("__IMAGES_JSON__", json.dumps(images)).replace(
        "__PLACE_JSON__", json.dumps(place_name)
    )
    scripts = [gallery_script]
    if missing_fields:
        scripts.append(_ENRICHMENT_SCRIPT_TEMPLATE.replace("__SLUG_JSON__", json.dumps(str(place.get("slug") or ""))))
    html = html.replace("</body>", f"{' '.join(scripts)}\n</body>", 1)
    return html


def _normalized_place(doc: dict[str, Any]) -> dict[str, Any]:
    place = copy.deepcopy(doc)
    address = dict(place.get("alamat") or {})
    if address.get("alamat_lengkap") and not address.get("full_address"):
        address["full_address"] = address["alamat_lengkap"]
    place["alamat"] = address
    return place


@router.get("/{category_slug}/{property_slug}", response_class=HTMLResponse)
async def destination_detail_gallery_refactor(request: Request, category_slug: str, property_slug: str):
    properties_col = get_collection("properties")
    doc = await properties_col.find_one({"slug": property_slug})

    if not doc:
        html = templates.env.get_template("public/404.html").render(
            {
                "request": request,
                "title": "Destination not found",
                "message": "We couldn’t find this place.",
            }
        )
        return HTMLResponse(content=html, status_code=404)

    pricing_docs = await get_collection("pricing").find(
        {
            "target.source": "properties",
            "target.slug": property_slug,
        }
    ).to_list(length=100)

    place = _normalized_place(doc)
    place_name = place.get("nama_tempat") or place.get("name") or place.get("title") or property_slug.replace("-", " ").title()
    canonical_category = str(place.get("tipe_produk") or category_slug).replace("_", "-")
    base_url = str(getattr(settings, "BASE_URL", "") or request.base_url).rstrip("/")
    canonical_url = f"{base_url}/destinations/{canonical_category}/{property_slug}"
    title, description = _seo_values(place, place_name)
    missing_fields = get_missing_enrichment_fields(place)
    jsonld = None if missing_fields else _destination_jsonld(place, place_name, description, canonical_url, canonical_category)
    images = _all_images(place)

    context = {
        "request": request,
        "title": title,
        "description": description,
        "place": place,
        "pricing_info": pricing_docs[0] if pricing_docs else None,
        "category_slug": canonical_category,
        "property_slug": property_slug,
        "place_name": place_name,
        "_humanize_label": _humanize_label,
        "_image_url": _image_url,
        "google_maps_api_key": getattr(settings, "GOOGLE_MAPS_API_KEY", ""),
        # Disable the legacy all-or-nothing lazy script. This patch injects targeted skeletons and safe enrichment.
        "needs_enrichment": False,
    }
    html = templates.env.get_template("public/destination_detail.html").render(context)
    head_markup = _head_markup(title, description, canonical_url, images[0] if images else "", jsonld)
    rendered = _inject_detail_html(html, place, place_name, missing_fields, head_markup)
    response = HTMLResponse(content=rendered)
    response.headers["Cache-Control"] = "no-store, max-age=0" if missing_fields else "public, max-age=300"
    return response


@router.post("/{property_slug}/enrich", response_class=JSONResponse)
async def enrich_destination_missing_fields(property_slug: str):
    result = await enrich_missing_property_fields(property_slug)
    status_code = 404 if result.get("status") == "not_found" else 200
    response = JSONResponse(result, status_code=status_code)
    response.headers["Cache-Control"] = "no-store, max-age=0"
    return response


@router.get("/enrichment/{property_slug}/status", response_class=JSONResponse)
async def destination_enrichment_status(property_slug: str):
    result = await get_property_enrichment_status(property_slug)
    status_code = 404 if result.get("status") == "not_found" else 200
    response = JSONResponse(result, status_code=status_code)
    response.headers["Cache-Control"] = "no-store, max-age=0"
    return response


def _promote_route(endpoint_name: str, target_index: int) -> None:
    for index, route in enumerate(router.routes):
        endpoint = getattr(route, "endpoint", None)
        if getattr(endpoint, "__name__", "") != endpoint_name:
            continue
        promoted = router.routes.pop(index)
        router.routes.insert(min(target_index, len(router.routes)), promoted)
        return


# Progressive category/data routes stay first. The patched detail and POST route must win over legacy equivalents.
_promote_route("progressive_category_data", 1)
_promote_route("destination_detail_gallery_refactor", 2)
_promote_route("enrich_destination_missing_fields", 3)
