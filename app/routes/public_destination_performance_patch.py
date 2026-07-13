from __future__ import annotations

import asyncio
import json
import re
from html import escape
from time import perf_counter
from typing import Any
from urllib.parse import urlsplit

from fastapi import Request
from fastapi.responses import HTMLResponse

from app.core.config import settings
from app.core.database import get_collection
from app.routes import public_destination_detail_gallery_patch as detail_patch
from app.routes import public_destinations
from app.routes.product_factory import _humanize_label, _image_url
from app.services.property_enrichment_service import get_missing_enrichment_fields

router = public_destinations.router

_TAILWIND_ASSET_VERSION = "20260713-1"

_PAGE_RESOURCES = f"""
<link rel="stylesheet" href="/static/css/tailwind.min.css?v={_TAILWIND_ASSET_VERSION}">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="preload" as="style" href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap" media="print" onload="this.media='all'">
<link rel="preload" as="style" href="https://fonts.googleapis.com/css2?family=Material+Symbols+Outlined:wght,FILL@100..700,0..1&display=swap">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Material+Symbols+Outlined:wght,FILL@100..700,0..1&display=swap" media="print" onload="this.media='all'">
<noscript>
  <link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap">
  <link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Material+Symbols+Outlined:wght,FILL@100..700,0..1&display=swap">
</noscript>
""".strip()

# The global production Tailwind build uses the main design-system tokens. These
# page-scoped overrides preserve the destination page's existing colors and
# default Tailwind radii, so removing the browser Tailwind runtime does not
# alter the current visual design.
_PAGE_THEME_STYLE = """
<style id="destination-production-theme">
  :root {
    --ds-background: 248 249 250;
    --ds-surface: 248 249 250;
    --ds-surface-dim: 225 227 228;
    --ds-surface-container-lowest: 255 255 255;
    --ds-surface-container-low: 243 244 245;
    --ds-surface-container: 237 238 239;
    --ds-surface-container-high: 231 232 233;
    --ds-surface-container-highest: 225 227 228;
    --ds-on-surface: 25 28 29;
    --ds-on-surface-variant: 61 74 61;
    --ds-primary: 0 110 46;
    --ds-on-primary: 255 255 255;
    --ds-primary-container: 0 177 79;
    --ds-on-primary-container: 0 58 21;
    --ds-secondary: 87 94 112;
    --ds-on-secondary: 255 255 255;
    --ds-secondary-container: 237 238 239;
    --ds-on-secondary-container: 25 28 29;
    --ds-outline: 109 123 108;
    --ds-outline-variant: 188 203 185;
    --ds-error: 186 26 26;
    --ds-on-error: 255 255 255;
  }
  .text-on-background { color: #191c1d; }
  .font-label-md,
  .font-display-lg { font-family: Inter, ui-sans-serif, system-ui, sans-serif; }
  .rounded-md { border-radius: .375rem; }
  .rounded-lg { border-radius: .5rem; }
  .rounded-xl { border-radius: .75rem; }
  .bg-\[\#E6F7ED\] { background-color: #e6f7ed; }
  .h-\[50px\] { height: 50px; }
  .h-\[300px\] { height: 300px; }
  .h-\[400px\] { height: 400px; }
  .max-w-\[178px\] { max-width: 178px; }
  .text-\[16px\] { font-size: 16px; }
  .text-\[20px\] { font-size: 20px; }
  @media (min-width: 768px) {
    .md\:h-\[500px\] { height: 500px; }
  }
</style>
""".strip()

_GALLERY_SCRIPT = """
<script id="destination-detail-gallery-refactor-js">
(function(){
  function setMainImage(button){
    const mainImage = document.getElementById('bd-gallery-main-image');
    if(!mainImage) return;
    mainImage.src = button.dataset.bdGallerySrc;
    mainImage.removeAttribute('srcset');
    document.querySelectorAll('[data-bd-gallery-index]').forEach(function(item){
      item.classList.toggle('is-active', item === button);
    });
  }
  document.querySelectorAll('[data-bd-gallery-src]').forEach(function(button){
    button.addEventListener('click', function(){ setMainImage(button); });
  });
})();
</script>
""".strip()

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

  function schedule(){
    const run = function(){
      if('requestIdleCallback' in window){
        window.requestIdleCallback(start, {timeout: 1500});
      } else {
        window.setTimeout(start, 500);
      }
    };
    if(document.readyState === 'complete'){
      run();
    } else {
      window.addEventListener('load', run, {once:true});
    }
  }
  schedule();
})();
</script>
""".strip()

_MAP_SCRIPT_PATTERN = re.compile(
    r'<script async defer src="(https://maps\.googleapis\.com/maps/api/js\?key=[^"]+&callback=initMap)"></script>'
)

_HEAD_RUNTIME_PATTERN = re.compile(
    r'<link href="https://fonts\.googleapis\.com/css2\?family=Inter:[^"]+" rel="stylesheet"/>\s*'
    r'<link href="https://fonts\.googleapis\.com/css2\?family=Material\+Symbols\+Outlined:[^"]+" rel="stylesheet"/>\s*'
    r'<script src="https://cdn\.tailwindcss\.com[^"]*"></script>\s*'
    r'<script id="tailwind-config">.*?</script>',
    flags=re.DOTALL,
)

_GALLERY_SECTION_PATTERN = re.compile(
    r'(<!-- Hero Gallery -->).*?(<div class="grid grid-cols-1 lg:grid-cols-3 gap-10">)',
    flags=re.DOTALL,
)


def _image_metadata(place: dict[str, Any]) -> dict[str, tuple[int | None, int | None]]:
    enrichment = place.get("enrichment") if isinstance(place.get("enrichment"), dict) else {}
    items = enrichment.get("image_items") if isinstance(enrichment.get("image_items"), list) else []
    metadata: dict[str, tuple[int | None, int | None]] = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        url = str(item.get("url") or "").strip()
        if not url:
            continue
        try:
            width = int(item.get("width")) if item.get("width") else None
            height = int(item.get("height")) if item.get("height") else None
        except (TypeError, ValueError):
            width = None
            height = None
        metadata[url] = (width, height)
        metadata[_image_url(url)] = (width, height)
    return metadata


def _gallery_items(place: dict[str, Any]) -> list[dict[str, Any]]:
    metadata = _image_metadata(place)
    items: list[dict[str, Any]] = []
    for index, url in enumerate(detail_patch._gallery_images(place)):
        width, height = metadata.get(url, (None, None))
        items.append(
            {
                "url": url,
                "width": width or (1600 if index == 0 else 800),
                "height": height or (1200 if index == 0 else 600),
            }
        )
    return items


def _image_tag(
    item: dict[str, Any],
    *,
    alt: str,
    image_id: str | None = None,
    eager: bool = False,
) -> str:
    attributes = [
        f'src="{escape(str(item["url"]), quote=True)}"',
        f'alt="{escape(alt, quote=True)}"',
        f'width="{int(item["width"])}"',
        f'height="{int(item["height"])}"',
        'class="w-full h-full object-cover"',
        'decoding="async"',
    ]
    if image_id:
        attributes.append(f'id="{escape(image_id, quote=True)}"')
    if eager:
        attributes.extend(
            [
                'loading="eager"',
                'fetchpriority="high"',
                'sizes="(max-width: 767px) 100vw, 75vw"',
            ]
        )
    else:
        attributes.extend(['loading="lazy"', 'fetchpriority="low"'])
    return f'<img {" ".join(attributes)}>'


def _thumb_button(item: dict[str, Any], place_name: str, index: int) -> str:
    image = _image_tag(item, alt=f"{place_name} image {index + 1}")
    return (
        '<button type="button" class="bd-detail-gallery-thumb" '
        f'data-bd-gallery-index="{index}" '
        f'data-bd-gallery-src="{escape(str(item["url"]), quote=True)}" '
        f'aria-label="View image {index + 1} of {escape(place_name, quote=True)}">'
        f'{image}</button>'
    )


def _gallery_html(place: dict[str, Any], place_name: str) -> str:
    items = _gallery_items(place)
    if not items:
        return (
            '<div class="w-full h-[300px] mb-10 rounded-xl bg-surface-container flex items-center justify-center">'
            '<span class="material-symbols-outlined text-6xl text-primary/30">image</span>'
            '</div>'
        )

    has_thumbs = len(items) > 1
    main_col = "md:col-span-3" if has_thumbs else "md:col-span-4"
    main_image = _image_tag(items[0], alt=place_name, image_id="bd-gallery-main-image", eager=True)
    desktop_thumbs = "".join(_thumb_button(item, place_name, index) for index, item in enumerate(items[1:], start=1))
    mobile_thumbs = "".join(_thumb_button(item, place_name, index) for index, item in enumerate(items))
    desktop = ""
    if has_thumbs:
        rows = min(len(items) - 1, 4)
        desktop = (
            '<div class="hidden md:grid gap-4 h-full row-span-2" '
            f'style="grid-template-rows: repeat({rows}, minmax(0, 1fr));">'
            f'{desktop_thumbs}</div>'
        )
    mobile = (
        f'<div class="bd-detail-gallery-mobile-strip md:hidden mb-10">{mobile_thumbs}</div>'
        if has_thumbs
        else ""
    )
    return (
        '<div class="bd-detail-gallery grid grid-cols-1 md:grid-cols-4 grid-rows-2 gap-4 '
        'h-[400px] md:h-[500px] mb-10 rounded-xl overflow-hidden">'
        f'<div class="bd-detail-gallery-main {main_col} row-span-2 relative overflow-hidden bg-surface-container">'
        f'{main_image}</div>{desktop}</div>{mobile}'
    )


def _replace_gallery(html: str, place: dict[str, Any], place_name: str) -> str:
    gallery = _gallery_html(place, place_name)
    return _GALLERY_SECTION_PATTERN.sub(
        lambda match: f'{match.group(1)}\n{gallery}\n{match.group(2)}',
        html,
        count=1,
    )


def _replace_runtime_resources(html: str) -> str:
    replaced, count = _HEAD_RUNTIME_PATTERN.subn(_PAGE_RESOURCES, html, count=1)
    if count:
        return replaced

    # Defensive fallbacks if formatting in the source template changes.
    html = re.sub(r'<script src="https://cdn\.tailwindcss\.com[^"]*"></script>', '', html, count=1)
    html = re.sub(r'<script id="tailwind-config">.*?</script>', '', html, count=1, flags=re.DOTALL)
    html = re.sub(r'<link href="https://fonts\.googleapis\.com/css2\?family=Inter:[^"]+" rel="stylesheet"/>', '', html, count=1)
    html = re.sub(r'<link href="https://fonts\.googleapis\.com/css2\?family=Material\+Symbols\+Outlined:[^"]+" rel="stylesheet"/>', '', html, count=1)
    return html.replace('</head>', f'{_PAGE_RESOURCES}\n</head>', 1)


def _lazy_map_loader(match: re.Match[str]) -> str:
    source = match.group(1).replace('&amp;', '&')
    source_json = json.dumps(source)
    return f"""
<script id="destination-map-lazy-loader">
(function(){{
  const mapElement = document.getElementById('destination-map');
  if(!mapElement) return;
  let loaded = false;
  function loadMap(){{
    if(loaded) return;
    loaded = true;
    const script = document.createElement('script');
    script.src = {source_json};
    script.async = true;
    script.defer = true;
    document.head.appendChild(script);
  }}
  if('IntersectionObserver' in window){{
    const observer = new IntersectionObserver(function(entries){{
      if(entries.some(function(entry){{ return entry.isIntersecting; }})){{
        observer.disconnect();
        loadMap();
      }}
    }}, {{rootMargin:'400px 0px'}});
    observer.observe(mapElement);
  }} else {{
    window.addEventListener('load', function(){{ window.setTimeout(loadMap, 1000); }}, {{once:true}});
  }}
}})();
</script>
""".strip()


def _lazy_load_map(html: str) -> str:
    return _MAP_SCRIPT_PATTERN.sub(_lazy_map_loader, html, count=1)


def _hero_resource_hints(place: dict[str, Any]) -> str:
    items = _gallery_items(place)
    if not items:
        return ""
    hero_url = str(items[0]["url"])
    hints = [
        f'<link rel="preload" as="image" href="{escape(hero_url, quote=True)}" fetchpriority="high">'
    ]
    parsed = urlsplit(hero_url)
    if parsed.scheme and parsed.netloc:
        origin = f"{parsed.scheme}://{parsed.netloc}"
        hints.insert(0, f'<link rel="preconnect" href="{escape(origin, quote=True)}" crossorigin>')
        hints.insert(1, f'<link rel="dns-prefetch" href="//{escape(parsed.netloc, quote=True)}">')
    return "\n".join(hints)


def _optimize_logo(html: str) -> str:
    pattern = re.compile(
        r'(<img class="h-\[50px\] w-auto max-w-\[178px\] object-contain" '
        r'src="/static/uploads/logos/LOGO%20VERTIKAL\.webp" alt="Bro Dewata")>'
    )
    return pattern.sub(r'\1 width="178" height="50" decoding="async">', html, count=1)


def _render_optimized_html(
    html: str,
    place: dict[str, Any],
    place_name: str,
    missing_fields: list[str],
    seo_head: str,
) -> str:
    html = _replace_runtime_resources(html)
    html = _replace_gallery(html, place, place_name)
    html = detail_patch._inject_missing_section_skeletons(html, missing_fields)
    if missing_fields:
        html = detail_patch._inject_enrichment_banner(html)
    html = _lazy_load_map(html)
    html = _optimize_logo(html)

    head_additions = "\n".join(
        item
        for item in (
            _hero_resource_hints(place),
            detail_patch._GALLERY_STYLE,
            _PAGE_THEME_STYLE,
            seo_head,
        )
        if item
    )
    html = html.replace('</head>', f'{head_additions}\n</head>', 1)

    scripts = [_GALLERY_SCRIPT]
    if missing_fields:
        scripts.append(
            _ENRICHMENT_SCRIPT_TEMPLATE.replace(
                '__SLUG_JSON__', json.dumps(str(place.get('slug') or ''))
            )
        )
    return html.replace('</body>', f'{" ".join(scripts)}\n</body>', 1)


@router.get('/{category_slug}/{property_slug}', response_class=HTMLResponse)
async def destination_detail_performance(
    request: Request,
    category_slug: str,
    property_slug: str,
):
    started = perf_counter()
    properties_col = get_collection('properties')
    pricing_col = get_collection('pricing')

    db_started = perf_counter()
    property_task = properties_col.find_one({'slug': property_slug})
    pricing_task = pricing_col.find(
        {
            'target.source': 'properties',
            'target.slug': property_slug,
        }
    ).limit(1).to_list(length=1)
    doc, pricing_docs = await asyncio.gather(property_task, pricing_task)
    db_ms = (perf_counter() - db_started) * 1000

    if not doc:
        html = detail_patch.templates.env.get_template('public/404.html').render(
            {
                'request': request,
                'title': 'Destination not found',
                'message': 'We couldn’t find this place.',
            }
        )
        response = HTMLResponse(content=html, status_code=404)
        response.headers['Server-Timing'] = f'db;dur={db_ms:.1f}'
        return response

    render_started = perf_counter()
    place = detail_patch._normalized_place(doc)
    place_name = (
        place.get('nama_tempat')
        or place.get('name')
        or place.get('title')
        or property_slug.replace('-', ' ').title()
    )
    canonical_category = str(place.get('tipe_produk') or category_slug).replace('_', '-')
    base_url = str(getattr(settings, 'BASE_URL', '') or request.base_url).rstrip('/')
    canonical_url = f'{base_url}/destinations/{canonical_category}/{property_slug}'
    title, description = detail_patch._seo_values(place, place_name)
    missing_fields = get_missing_enrichment_fields(place)
    jsonld = (
        None
        if missing_fields
        else detail_patch._destination_jsonld(
            place,
            place_name,
            description,
            canonical_url,
            canonical_category,
        )
    )
    all_images = detail_patch._all_images(place)
    seo_head = detail_patch._head_markup(
        title,
        description,
        canonical_url,
        all_images[0] if all_images else '',
        jsonld,
    )

    context = {
        'request': request,
        'title': title,
        'description': description,
        'place': place,
        'pricing_info': pricing_docs[0] if pricing_docs else None,
        'category_slug': canonical_category,
        'property_slug': property_slug,
        'place_name': place_name,
        '_humanize_label': _humanize_label,
        '_image_url': _image_url,
        'google_maps_api_key': getattr(settings, 'GOOGLE_MAPS_API_KEY', ''),
        # The optimized route owns targeted skeletons and enrichment requests.
        'needs_enrichment': False,
    }
    html = detail_patch.templates.env.get_template('public/destination_detail.html').render(context)
    rendered = _render_optimized_html(
        html,
        place,
        place_name,
        missing_fields,
        seo_head,
    )
    render_ms = (perf_counter() - render_started) * 1000
    total_ms = (perf_counter() - started) * 1000

    response = HTMLResponse(content=rendered)
    if missing_fields:
        response.headers['Cache-Control'] = 'no-store, max-age=0'
    else:
        response.headers['Cache-Control'] = (
            'public, max-age=300, s-maxage=900, stale-while-revalidate=86400'
        )
    response.headers['Server-Timing'] = (
        f'db;dur={db_ms:.1f}, render;dur={render_ms:.1f}, total;dur={total_ms:.1f}'
    )
    response.headers['Vary'] = 'Accept-Encoding'
    return response


def _promote_route(endpoint_name: str, target_index: int) -> None:
    for index, route in enumerate(router.routes):
        endpoint = getattr(route, 'endpoint', None)
        if getattr(endpoint, '__name__', '') != endpoint_name:
            continue
        promoted = router.routes.pop(index)
        router.routes.insert(min(target_index, len(router.routes)), promoted)
        return


# Keep progressive category and data routes first. This optimized SSR detail
# route must win over both the gallery patch and the original legacy detail.
_promote_route('destination_detail_performance', 2)
