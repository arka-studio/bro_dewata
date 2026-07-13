from __future__ import annotations

from typing import Any

from fastapi import Request
from fastapi.responses import HTMLResponse

from app.core.database import get_collection
from app.routes import public_destination_detail_gallery_patch as detail_patch
from app.routes import public_destinations
from app.routes.product_factory import _image_url
from app.services.image_variant_service import (
    destination_needs_image_variants,
    enqueue_image_variant_job,
    gallery_image_payloads,
    image_variant_enabled_for_slug,
)

router = public_destinations.router
_original_detail_endpoint = detail_patch.destination_detail_gallery_refactor

_VARIANT_GALLERY_SCRIPT_TEMPLATE = r"""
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

  function imageAttributes(image, thumbnail, altText){
    const src = thumbnail ? image.thumb_src : image.src;
    const srcset = thumbnail ? image.thumb_srcset : image.srcset;
    const sizes = thumbnail ? image.thumb_sizes : image.sizes;
    const width = thumbnail ? image.thumb_width : image.width;
    const height = thumbnail ? image.thumb_height : image.height;
    const attrs = [
      'src="' + esc(src) + '"',
      'alt="' + esc(altText) + '"',
      'width="' + Number(width || 1) + '"',
      'height="' + Number(height || 1) + '"',
      'decoding="async"'
    ];
    if(srcset) attrs.push('srcset="' + esc(srcset) + '"');
    if(sizes) attrs.push('sizes="' + esc(sizes) + '"');
    if(thumbnail){
      attrs.push('loading="lazy"');
      attrs.push('fetchpriority="low"');
    } else {
      attrs.push('loading="eager"');
      attrs.push('fetchpriority="high"');
      attrs.push('id="bd-gallery-main-image"');
    }
    return attrs.join(' ');
  }

  function setMainImage(index){
    const image = images[index];
    const mainImg = document.getElementById('bd-gallery-main-image');
    if(!image || !mainImg) return;
    mainImg.src = image.src;
    if(image.srcset){
      mainImg.srcset = image.srcset;
      mainImg.sizes = image.sizes || '(max-width: 767px) 100vw, 75vw';
    } else {
      mainImg.removeAttribute('srcset');
      mainImg.removeAttribute('sizes');
    }
    mainImg.width = Number(image.width || 1);
    mainImg.height = Number(image.height || 1);
    mainImg.alt = placeName + ' image ' + (index + 1);
    document.querySelectorAll('[data-bd-gallery-index]').forEach(function(btn){
      btn.classList.toggle('is-active', Number(btn.dataset.bdGalleryIndex) === index);
    });
  }

  function thumbButton(image, index){
    return '<button type="button" class="bd-detail-gallery-thumb' + (index === 0 ? ' is-active' : '') + '" data-bd-gallery-index="' + index + '" aria-label="View image ' + (index + 1) + ' of ' + esc(placeName) + '"><img ' + imageAttributes(image, true, placeName + ' image ' + (index + 1)) + '></button>';
  }

  const hasThumbs = images.length > 1;
  const desktopThumbs = images.slice(1).map(function(image, offset){ return thumbButton(image, offset + 1); }).join('');
  const mobileThumbs = images.map(function(image, index){ return thumbButton(image, index); }).join('');
  const mainCol = hasThumbs ? 'md:col-span-3' : 'md:col-span-4';
  const galleryHtml = '<div class="bd-detail-gallery grid grid-cols-1 md:grid-cols-4 grid-rows-2 gap-4 h-[400px] md:h-[500px] mb-10 rounded-xl overflow-hidden">' +
    '<div class="bd-detail-gallery-main ' + mainCol + ' row-span-2 relative overflow-hidden bg-surface-container">' +
      '<img ' + imageAttributes(images[0], false, placeName) + '>' +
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

  document.querySelectorAll('[data-bd-gallery-index]').forEach(function(btn){
    btn.addEventListener('click', function(){
      setMainImage(Number(btn.dataset.bdGalleryIndex));
    });
  });
})();
</script>
"""


def _public_image_url(value: Any) -> str:
    return str(_image_url(str(value or "")) or "")


def _variant_gallery_images(place: dict[str, Any]) -> list[dict[str, Any]]:
    payloads = gallery_image_payloads(place, limit=5)
    for payload in payloads:
        payload["original_url"] = _public_image_url(payload.get("original_url"))
        payload["src"] = _public_image_url(payload.get("src"))
        payload["thumb_src"] = _public_image_url(payload.get("thumb_src"))
    return payloads


# The existing injection helper resolves these globals at request time. This
# keeps all gallery structure and behavior intact while adding srcset metadata.
detail_patch._gallery_images = _variant_gallery_images
detail_patch._GALLERY_SCRIPT_TEMPLATE = _VARIANT_GALLERY_SCRIPT_TEMPLATE


@router.get("/{category_slug}/{property_slug}", response_class=HTMLResponse)
async def destination_detail_with_image_variants(
    request: Request,
    category_slug: str,
    property_slug: str,
):
    variant_state: str | None = None
    variants_pending = False
    if image_variant_enabled_for_slug(property_slug):
        doc = await get_collection("properties").find_one({"slug": property_slug})
        if doc:
            if destination_needs_image_variants(doc):
                variants_pending = await enqueue_image_variant_job(doc)
                variant_state = "pending" if variants_pending else "unavailable"
            else:
                variant_state = "completed"

    response = await _original_detail_endpoint(request, category_slug, property_slug)
    if variants_pending:
        response.headers["Cache-Control"] = "no-store, max-age=0"
    if variant_state:
        response.headers["X-Bro-Dewata-Image-Variants"] = variant_state
    return response


def _promote_route(endpoint_name: str, target_index: int) -> None:
    for index, route in enumerate(router.routes):
        endpoint = getattr(route, "endpoint", None)
        if getattr(endpoint, "__name__", "") != endpoint_name:
            continue
        promoted = router.routes.pop(index)
        router.routes.insert(min(target_index, len(router.routes)), promoted)
        return


# Progressive category/data routes stay first. The variant-aware detail wrapper
# must win over the existing destination detail endpoint.
_promote_route("destination_detail_with_image_variants", 2)
