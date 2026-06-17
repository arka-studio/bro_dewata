from __future__ import annotations

import json

from fastapi import Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app.core.config import settings
from app.core.database import get_collection
from app.routes import public_destinations
from app.routes.product_factory import _humanize_label, _image_url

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
  if(oldGallery) {
    const wrapper = document.createElement('div');
    wrapper.innerHTML = galleryHtml;
    const first = wrapper.firstElementChild;
    const second = first ? first.nextElementSibling : null;
    oldGallery.replaceWith(first);
    if(second && first) first.insertAdjacentElement('afterend', second);
  }

  document.querySelectorAll('[data-bd-gallery-src]').forEach(function(btn){
    btn.addEventListener('click', function(){
      setMainImage(btn.dataset.bdGallerySrc, Number(btn.dataset.bdGalleryIndex));
    });
  });
})();
</script>
"""


def _gallery_images(place: dict) -> list[str]:
    raw_images = place.get("images") or []
    if not isinstance(raw_images, list):
        raw_images = []

    candidates: list[str] = []
    for image in raw_images:
        if image and image not in candidates:
            candidates.append(str(image))

    cover = place.get("cover_url")
    if cover and cover not in candidates:
        candidates.insert(0, str(cover))

    return [_image_url(image) for image in candidates[:5] if image]


def _inject_detail_gallery(html: str, place: dict, place_name: str) -> str:
    html = html.replace("Generating content with AI...", "Gathering data...")
    images = _gallery_images(place)
    if not images:
        return html

    script = _GALLERY_SCRIPT_TEMPLATE.replace("__IMAGES_JSON__", json.dumps(images)).replace("__PLACE_JSON__", json.dumps(place_name))
    if "destination-detail-gallery-refactor-css" not in html:
        html = html.replace("</head>", f"{_GALLERY_STYLE}\n</head>")
    if "destination-detail-gallery-refactor-js" not in html:
        html = html.replace("</body>", f"{script}\n</body>")
    return html


@router.get("/{category_slug}/{property_slug}", response_class=HTMLResponse)
async def destination_detail_gallery_refactor(request: Request, category_slug: str, property_slug: str):
    properties_col = get_collection("properties")
    doc = await properties_col.find_one({"slug": property_slug})

    if not doc:
        html = templates.env.get_template("public/404.html").render({
            "request": request,
            "title": "Destination not found",
            "message": "We couldn’t find this place.",
        })
        return HTMLResponse(content=html, status_code=404)

    pricing_docs = await get_collection("pricing").find({
        "target.source": "properties",
        "target.slug": property_slug,
    }).to_list(length=100)

    doc_name = doc.get("nama_tempat") or doc.get("name") or doc.get("title") or property_slug.replace("-", " ").title()
    short_desc = doc.get("short_description") or doc.get("description") or ""
    description_meta = short_desc[:150] + "..." if len(short_desc) > 150 else short_desc
    if not description_meta:
        description_meta = f"Explore {doc_name} in Bali with Bro Dewata."

    faqs = doc.get("faqs") or doc.get("faq") or []
    jalur_wisata = doc.get("jalur_wisata")
    konten_halaman_website = doc.get("konten_halaman_website")
    needs_enrichment = not (faqs and jalur_wisata and konten_halaman_website)

    context = {
        "request": request,
        "title": f"{doc_name} - Bro Dewata",
        "description": description_meta,
        "place": doc,
        "pricing_info": pricing_docs[0] if pricing_docs else None,
        "category_slug": category_slug,
        "property_slug": property_slug,
        "place_name": doc_name,
        "_humanize_label": _humanize_label,
        "_image_url": _image_url,
        "google_maps_api_key": getattr(settings, "GOOGLE_MAPS_API_KEY", ""),
        "needs_enrichment": needs_enrichment,
    }
    html = templates.env.get_template("public/destination_detail.html").render(context)
    return HTMLResponse(content=_inject_detail_gallery(html, doc, doc_name))


# Put detail refactor after progressive category/data routes but before legacy detail route.
if len(router.routes) >= 3:
    detail_route = router.routes.pop()
    router.routes.insert(2, detail_route)
