from __future__ import annotations

from typing import Any

from fastapi import Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app.core.config import settings
from app.core.public_site_config import PUBLIC_SITE_CONFIG
from app.routes import admin_packages


router = admin_packages.router
templates = Jinja2Templates(directory="app/templates")

PAGE_PATH = "/why-choose-bro-dewata"
PAGE_TITLE = "Why Choose Bro Dewata for Bali Trip Planning"
PAGE_DESCRIPTION = (
    "Discover how Bro Dewata combines curated quality, smarter trip flow, "
    "and local Bali support to create reliable and stress-free travel experiences."
)

PILLAR_ITEMS: tuple[dict[str, str], ...] = (
    {
        "name": "Curated Quality",
        "description": (
            "Selected Bali travel services evaluated for reliability, comfort, safety, "
            "service quality, and genuine local relevance."
        ),
        "url_fragment": "why-curated-quality",
    },
    {
        "name": "Smarter Trip Flow",
        "description": (
            "Practical Bali route planning that groups nearby destinations, considers "
            "traffic and timing, and reduces unnecessary travel."
        ),
        "url_fragment": "why-smarter-flow",
    },
    {
        "name": "Local Support",
        "description": (
            "Bali-based assistance for itinerary changes, weather, traffic, reservations, "
            "and unexpected issues during the trip."
        ),
        "url_fragment": "why-local-support",
    },
)

FAQ_ITEMS: tuple[dict[str, str], ...] = (
    {
        "question": "What makes Bro Dewata different from standard travel agencies in Bali?",
        "answer": (
            "Unlike traditional agencies that offer generic, mass-market packages, Bro Dewata acts as "
            "an on-the-ground trip planning partner. We focus on Curated Quality, Smarter Trip Flow, "
            "and dedicated Local Support to create a reliable and stress-free Bali travel experience."
        ),
    },
    {
        "question": "How do you select your partner hotels, drivers, and activities?",
        "answer": (
            "Our local team evaluates partners for reliability, comfort, safety, service quality, and "
            "genuine local relevance. We prioritize proven service providers instead of relying only "
            "on online ratings."
        ),
    },
    {
        "question": 'What exactly is a "Smarter Trip Flow"?',
        "answer": (
            "Smarter Trip Flow is our method for building practical Bali itineraries. We group nearby "
            "destinations, account for traffic and timing, reduce unnecessary travel, and balance "
            "activities with enough time to rest."
        ),
    },
    {
        "question": "What happens if I experience an emergency or want to change my plans while in Bali?",
        "answer": (
            "Our Bali-based support team can help adjust reservations, recommend alternatives, respond "
            "to weather or traffic changes, and assist with unexpected issues during your trip."
        ),
    },
    {
        "question": "Can I customize the itinerary once I arrive in Bali?",
        "answer": (
            "Yes. Your itinerary can be adjusted around your preferences, the weather, your energy level, "
            "or spontaneous plans. Our local team can help reorganize the route while keeping the trip practical."
        ),
    },
)


def _normalized_base_url() -> str:
    return str(settings.BASE_URL or "https://brodewata.com").strip().rstrip("/")


def _international_phone() -> str:
    digits = "".join(
        character
        for character in PUBLIC_SITE_CONFIG.whatsapp_number
        if character.isdigit()
    )
    return f"+{digits}" if digits else ""


def _build_json_ld(base_url: str) -> dict[str, Any]:
    home_url = f"{base_url}/"
    page_url = f"{base_url}{PAGE_PATH}"
    logo_url = f"{base_url}/static/uploads/logos/LOGO%20VERTIKAL.webp"

    organization_id = f"{home_url}#organization"
    website_id = f"{home_url}#website"
    logo_id = f"{home_url}#logo"
    webpage_id = f"{page_url}#webpage"
    pillars_id = f"{page_url}#pillars"
    breadcrumb_id = f"{page_url}#breadcrumb"
    faq_id = f"{page_url}#faq"
    phone = _international_phone()

    organization: dict[str, Any] = {
        "@type": "TravelAgency",
        "@id": organization_id,
        "name": PUBLIC_SITE_CONFIG.brand_name,
        "legalName": PUBLIC_SITE_CONFIG.legal_company_name,
        "url": home_url,
        "logo": {"@id": logo_id},
        "image": {"@id": logo_id},
        "description": (
            "Bro Dewata provides curated Bali experiences, private transportation, "
            "travel packages, custom itineraries, and local trip support."
        ),
        "email": PUBLIC_SITE_CONFIG.email,
        "address": {
            "@type": "PostalAddress",
            "streetAddress": PUBLIC_SITE_CONFIG.address_line_1,
            "addressLocality": "Denpasar",
            "addressRegion": "Bali",
            "postalCode": "80221",
            "addressCountry": "ID",
        },
        "areaServed": {
            "@type": "AdministrativeArea",
            "name": "Bali",
        },
        "currenciesAccepted": "IDR",
    }
    if phone:
        organization["telephone"] = phone
        organization["contactPoint"] = {
            "@type": "ContactPoint",
            "telephone": phone,
            "contactType": "customer support",
            "areaServed": "ID",
            "availableLanguage": ["English", "Indonesian"],
        }

    pillars = {
        "@type": "ItemList",
        "@id": pillars_id,
        "name": "Why travelers choose Bro Dewata",
        "description": (
            "Three practical advantages behind Bro Dewata Bali trip planning and local support."
        ),
        "numberOfItems": len(PILLAR_ITEMS),
        "itemListOrder": "https://schema.org/ItemListOrderAscending",
        "itemListElement": [
            {
                "@type": "ListItem",
                "position": position,
                "item": {
                    "@type": "Thing",
                    "@id": f"{page_url}#{item['url_fragment']}",
                    "name": item["name"],
                    "description": item["description"],
                    "url": f"{page_url}#{item['url_fragment']}",
                },
            }
            for position, item in enumerate(PILLAR_ITEMS, start=1)
        ],
    }

    return {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "ImageObject",
                "@id": logo_id,
                "url": logo_url,
                "contentUrl": logo_url,
                "caption": f"{PUBLIC_SITE_CONFIG.brand_name} logo",
            },
            organization,
            {
                "@type": "WebSite",
                "@id": website_id,
                "url": home_url,
                "name": PUBLIC_SITE_CONFIG.brand_name,
                "publisher": {"@id": organization_id},
                "inLanguage": "en",
            },
            {
                "@type": "AboutPage",
                "@id": webpage_id,
                "url": page_url,
                "name": PAGE_TITLE,
                "description": PAGE_DESCRIPTION,
                "isPartOf": {"@id": website_id},
                "publisher": {"@id": organization_id},
                "about": {"@id": organization_id},
                "mainEntity": {"@id": organization_id},
                "breadcrumb": {"@id": breadcrumb_id},
                "hasPart": [
                    {"@id": pillars_id},
                    {"@id": faq_id},
                ],
                "keywords": [
                    "Bali trip planning",
                    "Bali travel agency",
                    "Bali private transport",
                    "Bali itinerary planning",
                    "Bro Dewata",
                ],
                "inLanguage": "en",
            },
            pillars,
            {
                "@type": "BreadcrumbList",
                "@id": breadcrumb_id,
                "itemListElement": [
                    {
                        "@type": "ListItem",
                        "position": 1,
                        "name": "Home",
                        "item": home_url,
                    },
                    {
                        "@type": "ListItem",
                        "position": 2,
                        "name": "Why Choose Bro Dewata",
                        "item": page_url,
                    },
                ],
            },
            {
                "@type": "FAQPage",
                "@id": faq_id,
                "url": f"{page_url}#frequently-asked-questions",
                "mainEntity": [
                    {
                        "@type": "Question",
                        "name": item["question"],
                        "acceptedAnswer": {
                            "@type": "Answer",
                            "text": item["answer"],
                        },
                    }
                    for item in FAQ_ITEMS
                ],
            },
        ],
    }


@router.get(PAGE_PATH, response_class=HTMLResponse, tags=["Pages"])
async def why_choose_bro_dewata(request: Request):
    base_url = _normalized_base_url()
    page_url = f"{base_url}{PAGE_PATH}"
    logo_url = f"{base_url}/static/uploads/logos/LOGO%20VERTIKAL.webp"

    return templates.TemplateResponse(
        "public/why_choose.html",
        {
            "request": request,
            "title": PAGE_TITLE,
            "description": PAGE_DESCRIPTION,
            "canonical_url": page_url,
            "social_image_url": logo_url,
            "faq_items": FAQ_ITEMS,
            "json_ld": _build_json_ld(base_url),
            "site": PUBLIC_SITE_CONFIG,
        },
    )
