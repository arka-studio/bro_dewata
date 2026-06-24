"""Seed action for the Sacred Union & Purification curated package."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import Depends
from fastapi.responses import RedirectResponse

from app.core.auth import require_admin
from app.core.database import get_collection
from app.routes import admin_packages
from app.routes.admin_curated_package_patch import _generate_seo


SACRED_UNION_SLUG = "sacred-union-purification-batukaru"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _sacred_union_doc() -> dict[str, Any]:
    overview = (
        "BRO DEWATA TOURS cordially invites married couples and honeymooners to embark on a "
        "transcendent, one-day spiritual journey. Conceptualized as a universal Tirtha Yatra "
        "holy pilgrimage, this exclusive tour is crafted to seek the blessings of Mother Earth "
        "for a harmonious and enduring marriage. Limited to a maximum of 8 pax or 4 couples per "
        "day to preserve its sanctity and exclusivity, this journey blends spiritual awakening, "
        "ancient culture, and Bali's magnificent natural landscapes."
    )
    doc: dict[str, Any] = {
        "name": "Sacred Union & Purification",
        "subtitle": "An Exclusive Spiritual Journey to Batukaru",
        "slug": SACRED_UNION_SLUG,
        "category_id": "tour-package",
        "package_type": "curated_experience",
        "experience_theme": "spiritual",
        "target_audience": ["Married couples", "Honeymooners", "Spiritual travel"],
        "vendor_slug": "bro-dewata",
        "overview": overview,
        "description": overview,
        "short_description": "An exclusive one-day spiritual journey for couples seeking blessing, purification, and cultural immersion in Bali.",
        "cover_url": "",
        "images": [],
        "story_sections": [
            {
                "title": "The Majesty of Pura Luhur Batukaru: A Sanctuary of Peace",
                "body": (
                    "Nestled serenely at the foot of Mount Batukaru, the second highest peak in Bali, "
                    "Pura Luhur Batukaru is one of the island's oldest and most revered Sad Kahyangan temples. "
                    "Far from the busy tourist crowds, this ancient sanctuary is enveloped by untouched tropical "
                    "rainforest, cool highland mist, moss-covered shrines, and traditional Meru pagodas. Within this "
                    "peaceful setting, couples are invited to cleanse the soul and receive blessings for their sacred union."
                ),
            }
        ],
        "itinerary": [
            {
                "title": "Graceful Departure",
                "description": "Private, comfortable pick-up from your hotel with a scenic transition from the city to the tranquil highlands of Mount Batukaru.",
            },
            {
                "title": "Arrival, Attire Fitting, and Philosophical Briefing",
                "description": "Upon arrival at Pura Luhur Batukaru, a certified English-speaking guide welcomes the couple, assists with Balinese temple attire, and explains the history, offerings, Panca Sembah prayer, and how to receive Tirtha holy water.",
                "location": "Pura Luhur Batukaru",
            },
            {
                "title": "The Sacred Purification (Melukat) at Pura Beji",
                "description": "Descend into the ancient forest to Pura Beji, the sacred water spring. Guided by the local Temple Priest, couples present Pejati offerings and join a serene purification prayer seeking blessing, protection, and harmony.",
                "location": "Pura Beji, Batukaru",
            },
            {
                "title": "Gastronomic Delight & Nature Trek at Jatiluwih",
                "description": "Continue to the UNESCO-listed Jatiluwih Rice Terraces for a romantic set lunch overlooking emerald rice fields, followed by a short nature walk through Bali's authentic agricultural landscape.",
                "location": "Jatiluwih Rice Terraces",
            },
            {
                "title": "Authentic Cultural Encounter: The Traditional Market",
                "description": "Visit a local traditional market such as Candikuning or a nearby village market for a brief cultural immersion into Balinese daily life, commerce, and community warmth.",
            },
            {
                "title": "Return to Sanctuary",
                "description": "As the late afternoon sun sets, your driver escorts you safely back to your hotel, concluding a profound spiritual milestone in Bali.",
            },
        ],
        "pricing": {
            "currency": "USD",
            "amount": 270,
            "unit": "per_couple",
            "label": "$270 USD per couple",
            "min_pax": 2,
            "max_pax": 8,
            "max_couples": 4,
        },
        "availability": {
            "available_days": ["tuesday", "wednesday", "thursday"],
            "booking_mode": "request_only",
            "notes": "Tours are available only every Tuesday, Wednesday, and Thursday.",
        },
        "inclusions": [
            "Private transportation: full-day use of a comfortable, air-conditioned private vehicle, including petrol and a professional driver.",
            "Professional guidance: experienced English-speaking guide as spiritual companion and cultural interpreter.",
            "Sacred offerings: one complete Pejati package, fresh flowers, incense, and Kwangen prepared for the couple's blessing.",
            "Basic donation (Sesari): mandatory basic offering donation is already covered.",
            "Traditional attire: basic Balinese temple outfit for both male and female guests.",
            "Entrance fees: admission tickets to Pura Luhur Batukaru and Jatiluwih Rice Terraces.",
            "Gastronomy: romantic set lunch for two overlooking Jatiluwih.",
            "Refreshments and logistics: bottled mineral water, parking fees, and toll charges.",
        ],
        "exclusions": [
            "Personal expenses such as souvenirs, extra snacks, or upgraded beverages.",
            "Additional voluntary donations to the temple or priest beyond the included Sesari.",
            "Travel insurance.",
            "Gratuities for guide and driver.",
        ],
        "important_notes": [
            "Women who are currently on their menstruation period are not allowed to enter the temple premises or participate in the Melukat ritual.",
            "Children under 5 years old are not allowed to participate in this specific tour.",
            "Guests are required to wear proper closed clothing. A white T-shirt or top covering the shoulders and chest is required; the lower body will be wrapped in the provided Kamben.",
        ],
        "faqs": [
            {
                "question": "Who is this journey designed for?",
                "answer": "This journey is designed for married couples and honeymooners seeking blessing, purification, and a deeper spiritual connection in Bali.",
            },
            {
                "question": "How many guests can join per day?",
                "answer": "The group is limited to a maximum of 8 pax or 4 couples per day to preserve the sanctity and exclusivity of the journey.",
            },
            {
                "question": "When is this tour available?",
                "answer": "This tour is available only on Tuesday, Wednesday, and Thursday.",
            },
            {
                "question": "Can women on menstruation join the purification ritual?",
                "answer": "In accordance with Balinese Hindu customs, women who are currently on their menstruation period are not allowed to enter the temple premises or participate in the Melukat ritual.",
            },
        ],
        "seo": {},
        "copywriting": {
            "seo_title": "Sacred Union & Purification: Spiritual Journey to Batukaru | Bro Dewata",
            "seo_description": "Exclusive one-day spiritual journey for married couples and honeymooners to Pura Luhur Batukaru, including Melukat purification, Jatiluwih lunch, private transport, and guide.",
            "short_description": "An exclusive spiritual journey to Batukaru for couples seeking blessing, purification, and cultural immersion in Bali.",
            "long_description": overview,
            "highlights": [
                "Sacred Melukat purification guided by the local Temple Priest",
                "Pura Luhur Batukaru, one of Bali's deeply revered Sad Kahyangan temples",
                "Romantic set lunch overlooking Jatiluwih Rice Terraces",
                "Private transport, English-speaking guide, offerings, attire, and entrance fees included",
            ],
            "itinerary": [],
            "faqs": [],
        },
        "unit": None,
        "destinations": [],
        "route": {"provider": None, "profile": None, "status": "not_required", "route_score": None, "warning_messages": [], "blocked_reasons": []},
        "pricing_preview": {"currency": "USD", "unit_total": 270, "note": "Curated package pricing is managed manually."},
        "overtime_policy": {"included_duration_hours": None, "overtime_per_hour": None, "note": "Curated package. Overtime policy is managed manually if needed."},
        "is_published": False,
        "is_popular": True,
        "is_route_valid": True,
    }
    doc["seo"] = _generate_seo(doc)
    return doc


@admin_packages.router.post("/admin/packages/seed/sacred-union", summary="Admin: Seed Sacred Union curated package")
async def seed_sacred_union_package(admin: dict = Depends(require_admin)):
    collection = get_collection("packages")
    seed = _sacred_union_doc()
    existing = await collection.find_one({"slug": SACRED_UNION_SLUG})
    now = _now()

    if existing:
        # Preserve operational fields and publish status; refresh content fields from the approved PDF package draft.
        update_doc = dict(seed)
        update_doc.pop("slug", None)
        update_doc.pop("created_at", None)
        update_doc["updated_at"] = now
        update_doc["is_published"] = existing.get("is_published", False)
        await collection.update_one({"_id": existing["_id"]}, {"$set": update_doc})
    else:
        seed["created_at"] = now
        seed["updated_at"] = now
        await collection.insert_one(seed)

    return RedirectResponse(url=f"/admin/packages/{SACRED_UNION_SLUG}/edit?seeded=1", status_code=303)
