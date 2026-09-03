from __future__ import annotations

import json
import re
from html import escape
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
from app.services.property_image_request_service import (
    enqueue_missing_property_images,
    property_needs_image_request,
)

router = public_destinations.router
_original_detail_endpoint = detail_patch.destination_detail_gallery_refactor
_original_inject_detail_html = detail_patch._inject_detail_html

_GALLERY_SECTION_RE = re.compile(
    r'(<!-- Hero Gallery -->).*?(<div class="grid grid-cols-1 lg:grid-cols-3 gap-10">)',
    flags=re.DOTALL,
)

_VARIANT_GALLERY_SCRIPT_TEMPLATE = r"""
<script id="destination-detail-gallery-refactor-js">
(function(){
  const images = __IMAGES_JSON__;
  const placeName = __PLACE_JSON__;
  if(!images.length) return;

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
        payload["thumb_sizes"] = "(max-width: 767px) 86px, 25vw"
    return payloads


def _image_attributes(
    payload: dict[str, Any],
    *,
    alt: str,
    thumbnail: bool,
    main: bool = False,
) -> str:
    src = payload.get("thumb_src") if thumbnail else payload.get("src")
    srcset = payload.get("thumb_srcset") if thumbnail else payload.get("srcset")
    sizes = payload.get("thumb_sizes") if thumbnail else payload.get("sizes")
    width = payload.get("thumb_width") if thumbnail else payload.get("width")
    height = payload.get("thumb_height") if thumbnail else payload.get("height")
    attrs = [
        f'src="{escape(str(src or ""), quote=True)}"',
        f'alt="{escape(alt, quote=True)}"',
        f'width="{int(width or 1)}"',
        f'height="{int(height or 1)}"',
        'decoding="async"',
    ]
    if srcset:
        attrs.append(f'srcset="{escape(str(srcset), quote=True)}"')
    if sizes:
        attrs.append(f'sizes="{escape(str(sizes), quote=True)}"')
    if thumbnail:
        attrs.extend(['loading="lazy"', 'fetchpriority="low"'])
    else:
        attrs.extend(['loading="eager"', 'fetchpriority="high"'])
    if main:
        attrs.append('id="bd-gallery-main-image"')
    return " ".join(attrs)


def _thumb_button(payload: dict[str, Any], place_name: str, index: int) -> str:
    active = " is-active" if index == 0 else ""
    image = _image_attributes(
        payload,
        alt=f"{place_name} image {index + 1}",
        thumbnail=True,
    )
    return (
        f'<button type="button" class="bd-detail-gallery-thumb{active}" '
        f'data-bd-gallery-index="{index}" '
        f'aria-label="View image {index + 1} of {escape(place_name, quote=True)}">'
        f'<img {image}></button>'
    )


def _server_gallery_html(place: dict[str, Any], place_name: str) -> str:
    payloads = _variant_gallery_images(place)
    if not payloads:
        return ""

    has_thumbs = len(payloads) > 1
    main_col = "md:col-span-3" if has_thumbs else "md:col-span-4"
    main_image = _image_attributes(
        payloads[0],
        alt=place_name,
        thumbnail=False,
        main=True,
    )
    desktop_thumbs = "".join(
        _thumb_button(payload, place_name, index)
        for index, payload in enumerate(payloads[1:], start=1)
    )
    mobile_thumbs = "".join(
        _thumb_button(payload, place_name, index)
        for index, payload in enumerate(payloads)
    )
    desktop_column = ""
    if has_thumbs:
        desktop_column = (
            '<div class="hidden md:grid gap-4 h-full row-span-2" '
            f'style="grid-template-rows: repeat({min(len(payloads) - 1, 4)}, minmax(0, 1fr));">'
            f'{desktop_thumbs}</div>'
        )
    mobile_strip = (
        f'<div class="bd-detail-gallery-mobile-strip md:hidden mb-10">{mobile_thumbs}</div>'
        if has_thumbs
        else ""
    )
    return (
        '<div class="bd-detail-gallery grid grid-cols-1 md:grid-cols-4 grid-rows-2 gap-4 '
        'h-[400px] md:h-[500px] mb-10 rounded-xl overflow-hidden">'
        f'<div class="bd-detail-gallery-main {main_col} row-span-2 relative overflow-hidden bg-surface-container">'
        f'<img {main_image}></div>{desktop_column}</div>{mobile_strip}'
    )


def _hero_preload(place: dict[str, Any]) -> str:
    payloads = _variant_gallery_images(place)
    if not payloads:
        return ""
    hero = payloads[0]
    attributes = [
        '<link rel="preload" as="image"',
        f'href="{escape(str(hero.get("src") or ""), quote=True)}"',
        'fetchpriority="high"',
    ]
    if hero.get("srcset"):
        attributes.append(
            f'imagesrcset="{escape(str(hero["srcset"]), quote=True)}"'
        )
    if hero.get("sizes"):
        attributes.append(
            f'imagesizes="{escape(str(hero["sizes"]), quote=True)}"'
        )
    return " ".join(attributes) + ">"


def _inject_detail_html_with_server_variants(*args, **kwargs):
    rendered = _original_inject_detail_html(*args, **kwargs)
    place = args[1] if len(args) > 1 else kwargs.get("place") or {}
    place_name = args[2] if len(args) > 2 else kwargs.get("place_name") or "Destination"
    gallery = _server_gallery_html(place, str(place_name))
    if gallery:
        rendered = _GALLERY_SECTION_RE.sub(
            lambda match: f'{match.group(1)}\n{gallery}\n{match.group(2)}',
            rendered,
            count=1,
        )
        preload = _hero_preload(place)
        if preload and preload not in rendered:
            rendered = rendered.replace("</head>", f"{preload}\n</head>", 1)
    return rendered


# The existing injection helper resolves these globals at request time. The
# gallery is now present in the initial HTML; JavaScript only changes the active
# hero when a thumbnail is clicked.
detail_patch._gallery_images = _variant_gallery_images
detail_patch._GALLERY_SCRIPT_TEMPLATE = _VARIANT_GALLERY_SCRIPT_TEMPLATE
detail_patch._inject_detail_html = _inject_detail_html_with_server_variants


@router.get("/{category_slug}/{property_slug}", response_class=HTMLResponse)
async def destination_detail_with_image_variants(
    request: Request,
    category_slug: str,
    property_slug: str,
):
    variant_state: str | None = None
    variants_pending = False
    image_request_state: str | None = None
    doc = await get_collection("properties").find_one({"slug": property_slug})
    if doc:
        if property_needs_image_request(doc):
            image_request_state = (
                "pending"
                if await enqueue_missing_property_images(doc)
                else "already-requested"
            )

        if image_variant_enabled_for_slug(property_slug):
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
    if image_request_state:
        response.headers["X-Bro-Dewata-Image-Request"] = image_request_state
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
_promote_route("progressive_category_data", 1)
_promote_route("destination_detail_with_image_variants", 2)
