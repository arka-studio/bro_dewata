from __future__ import annotations

import json
from typing import Any
from urllib.parse import urljoin

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app.core.database import get_collection
from app.routes.airport_transfer_booking_routes import templates
from app.core.config import settings
from app.core.public_site_config import PUBLIC_SITE_CONFIG

router = APIRouter()


def _absolute_url(value: str | None, base_url: str) -> str | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    if raw.startswith(("http://", "https://")):
        return raw
    return urljoin(base_url.rstrip("/") + "/", raw.lstrip("/"))


def _destination_json_ld(*, destination: dict[str, Any], title: str, description: str) -> str:
    base = str(settings.BASE_URL or "https://brodewata.com").strip().rstrip("/")
    slug = str(destination.get("slug") or "").strip()
    name = str(destination.get("name") or slug).strip()
    page_url = f"{base}/transportation/airport-transfer/{slug}"
    home_url = f"{base}/"
    airport_url = f"{base}/transportation/airport-transfer"
    organization_id = f"{home_url}#organization"
    webpage_id = f"{page_url}#webpage"
    service_id = f"{page_url}#service"
    destination_id = f"{page_url}#destination"
    breadcrumb_id = f"{page_url}#breadcrumb"

    hero = destination.get("hero") or {}
    hero_url = _absolute_url(hero.get("image"), base)
    trip = destination.get("trip_summary") or {}
    origin = (trip.get("origin") or {}).get("full_name") or "I Gusti Ngurah Rai International Airport"
    destination_place = (trip.get("destination") or {}).get("full_name") or name

    organization: dict[str, Any] = {
        "@type": "TravelAgency",
        "@id": organization_id,
        "name": PUBLIC_SITE_CONFIG.brand_name,
        "legalName": PUBLIC_SITE_CONFIG.legal_company_name,
        "url": home_url,
        "areaServed": {"@type": "AdministrativeArea", "name": "Bali"},
    }

    place: dict[str, Any] = {
        "@type": "Place",
        "@id": destination_id,
        "name": destination_place,
        "description": description,
        "containedInPlace": {"@type": "AdministrativeArea", "name": "Bali"},
    }
    if hero_url:
        place["image"] = hero_url

    service: dict[str, Any] = {
        "@type": "Service",
        "@id": service_id,
        "name": f"Bali Airport Transfer to {name}",
        "url": page_url,
        "description": description,
        "serviceType": "Private Bali airport transfer",
        "provider": {"@id": organization_id},
        "areaServed": place,
        "availableChannel": {
            "@type": "ServiceChannel",
            "serviceUrl": airport_url,
        },
    }

    duration = trip.get("estimated_duration") or {}
    if duration.get("normal_traffic"):
        service["additionalProperty"] = {
            "@type": "PropertyValue",
            "name": "Estimated normal traffic travel time",
            "value": duration["normal_traffic"],
        }

    webpage: dict[str, Any] = {
        "@type": "WebPage",
        "@id": webpage_id,
        "url": page_url,
        "name": title,
        "description": description,
        "isPartOf": {"@type": "WebSite", "url": home_url, "name": PUBLIC_SITE_CONFIG.brand_name},
        "mainEntity": {"@id": service_id},
        "about": {"@id": destination_id},
        "publisher": {"@id": organization_id},
        "breadcrumb": {"@id": breadcrumb_id},
        "inLanguage": "en",
    }
    if hero_url:
        webpage["primaryImageOfPage"] = {"@type": "ImageObject", "url": hero_url}

    graph: list[dict[str, Any]] = [organization, place, service, webpage, {
        "@type": "BreadcrumbList",
        "@id": breadcrumb_id,
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Home", "item": home_url},
            {"@type": "ListItem", "position": 2, "name": "Transportation", "item": f"{base}/transportation"},
            {"@type": "ListItem", "position": 3, "name": "Airport Transfer", "item": airport_url},
            {"@type": "ListItem", "position": 4, "name": name, "item": page_url},
        ],
    }]

    return json.dumps(
        {"@context": "https://schema.org", "@graph": graph},
        ensure_ascii=False,
        separators=(",", ":"),
    ).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


@router.get("/{slug}", response_class=HTMLResponse, tags=["Transportation"])
async def airport_transfer_destination(request: Request, slug: str):
    destination = await get_collection("airport_transfer_destinations").find_one(
        {"slug": slug, "status": "published"}
    )
    if not destination:
        return HTMLResponse("Destination not found", status_code=404)

    seo = destination.get("seo") or {}
    title = seo.get("title") or f"Bali Airport Transfer to {destination.get('name') or slug} | Bro Dewata"
    description = seo.get("meta_description") or seo.get("intro") or "Private Bali airport transfer from Ngurah Rai International Airport."
    json_ld = _destination_json_ld(destination=destination, title=title, description=description)

    return templates.TemplateResponse(
        "public/airport_transfer_destination.html",
        {
            "request": request,
            "destination": destination,
            "title": title,
            "description": description,
            "json_ld": json_ld,
        },
    )
