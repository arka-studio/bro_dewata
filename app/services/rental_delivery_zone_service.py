from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from bson import ObjectId

from app.core.database import get_collection

DELIVERY_ZONES_COLLECTION = "delivery_zones"

DEFAULT_DELIVERY_ZONES: list[dict[str, Any]] = [
    {
        "zone_code": "zone_1",
        "name": "Zone 1 - Core (Airport / Kuta / Seminyak / Sanur)",
        "coverage_areas": "Airport (DPS), Kuta, Legian, Seminyak, Sanur, Denpasar, Bro HQ",
        "delivery_fee": 0.0,
        "minimum_rental_days": 1,
        "is_active": True,
    },
    {
        "zone_code": "zone_2",
        "name": "Zone 2 - South Corridor (Canggu / Nusa Dua / Uluwatu / Jimbaran)",
        "coverage_areas": "Canggu, Nusa Dua, Uluwatu, Jimbaran, Ungasan, Pecatu, Berawa, Kerobokan",
        "delivery_fee": 10.0,
        "minimum_rental_days": 1,
        "is_active": True,
    },
    {
        "zone_code": "zone_3",
        "name": "Zone 3 - Central (Ubud / Gianyar / Tabanan Town)",
        "coverage_areas": "Ubud, Gianyar, Tabanan, Sukawati, Payangan, Tegallalang",
        "delivery_fee": 20.0,
        "minimum_rental_days": 2,
        "is_active": True,
    },
    {
        "zone_code": "zone_4",
        "name": "Zone 4 - East & North Central (Amed / Padangbai / Bedugul / Kintamani)",
        "coverage_areas": "Amed, Padangbai, Candi Dasa, Bedugul, Kintamani, Bangli, Karangasem",
        "delivery_fee": 35.0,
        "minimum_rental_days": 3,
        "is_active": True,
    },
    {
        "zone_code": "zone_5",
        "name": "Zone 5 - Far North & West (Lovina / Singaraja / Pemuteran / Gilimanuk)",
        "coverage_areas": "Lovina, Singaraja, Pemuteran, Gilimanuk, Negara, Tejakula, Buleleng",
        "delivery_fee": 50.0,
        "minimum_rental_days": 5,
        "is_active": True,
    },
]


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _format_zone(doc: dict[str, Any]) -> dict[str, Any]:
    if not doc:
        return {}
    doc_copy = dict(doc)
    doc_copy["_id"] = str(doc_copy["_id"])
    doc_copy["id"] = doc_copy.get("zone_code") or doc_copy["_id"]
    doc_copy["delivery_fee"] = float(doc_copy.get("delivery_fee") or 0.0)
    doc_copy["minimum_rental_days"] = int(doc_copy.get("minimum_rental_days") or 1)
    doc_copy["is_active"] = bool(doc_copy.get("is_active", True))
    return doc_copy


async def seed_default_delivery_zones(force: bool = False) -> list[dict[str, Any]]:
    col = get_collection(DELIVERY_ZONES_COLLECTION)
    existing_count = await col.count_documents({})
    if existing_count > 0 and not force:
        docs = await col.find({}).sort("delivery_fee", 1).to_list(length=100)
        return [_format_zone(d) for d in docs]

    if force:
        await col.delete_many({})

    now = _now_iso()
    to_insert = []
    for item in DEFAULT_DELIVERY_ZONES:
        doc = dict(item)
        doc["created_at"] = now
        doc["updated_at"] = now
        to_insert.append(doc)

    if to_insert:
        await col.insert_many(to_insert)

    docs = await col.find({}).sort("delivery_fee", 1).to_list(length=100)
    return [_format_zone(d) for d in docs]


async def list_delivery_zones(active_only: bool = False) -> list[dict[str, Any]]:
    col = get_collection(DELIVERY_ZONES_COLLECTION)
    count = await col.count_documents({})
    if count == 0:
        return await seed_default_delivery_zones()

    query = {"is_active": True} if active_only else {}
    docs = await col.find(query).sort("delivery_fee", 1).to_list(length=100)
    return [_format_zone(d) for d in docs]


async def get_delivery_zone(zone_id: str) -> dict[str, Any] | None:
    col = get_collection(DELIVERY_ZONES_COLLECTION)
    doc = None
    if ObjectId.is_valid(zone_id):
        doc = await col.find_one({"_id": ObjectId(zone_id)})
    if not doc:
        doc = await col.find_one({"zone_code": zone_id})
    return _format_zone(doc) if doc else None


async def create_delivery_zone(data: dict[str, Any]) -> dict[str, Any]:
    col = get_collection(DELIVERY_ZONES_COLLECTION)
    now = _now_iso()
    name = str(data.get("name") or "").strip()
    zone_code = str(data.get("zone_code") or "").strip().lower().replace(" ", "_")
    if not zone_code:
        zone_code = f"zone_{int(datetime.now().timestamp())}"

    doc = {
        "zone_code": zone_code,
        "name": name,
        "coverage_areas": str(data.get("coverage_areas") or "").strip(),
        "delivery_fee": float(data.get("delivery_fee") or 0.0),
        "minimum_rental_days": int(data.get("minimum_rental_days") or 1),
        "is_active": bool(data.get("is_active", True)),
        "created_at": now,
        "updated_at": now,
    }
    result = await col.insert_one(doc)
    doc["_id"] = result.inserted_id
    return _format_zone(doc)


async def update_delivery_zone(zone_id: str, data: dict[str, Any]) -> dict[str, Any] | None:
    col = get_collection(DELIVERY_ZONES_COLLECTION)
    query = {"_id": ObjectId(zone_id)} if ObjectId.is_valid(zone_id) else {"zone_code": zone_id}
    existing = await col.find_one(query)
    if not existing:
        return None

    update_fields: dict[str, Any] = {
        "updated_at": _now_iso(),
    }
    if "name" in data and data["name"] is not None:
        update_fields["name"] = str(data["name"]).strip()
    if "coverage_areas" in data and data["coverage_areas"] is not None:
        update_fields["coverage_areas"] = str(data["coverage_areas"]).strip()
    if "delivery_fee" in data and data["delivery_fee"] is not None:
        update_fields["delivery_fee"] = float(data["delivery_fee"])
    if "minimum_rental_days" in data and data["minimum_rental_days"] is not None:
        update_fields["minimum_rental_days"] = int(data["minimum_rental_days"])
    if "is_active" in data and data["is_active"] is not None:
        update_fields["is_active"] = bool(data["is_active"])

    await col.update_one(query, {"$set": update_fields})
    updated_doc = await col.find_one(query)
    return _format_zone(updated_doc) if updated_doc else None


async def toggle_delivery_zone_status(zone_id: str) -> dict[str, Any] | None:
    col = get_collection(DELIVERY_ZONES_COLLECTION)
    query = {"_id": ObjectId(zone_id)} if ObjectId.is_valid(zone_id) else {"zone_code": zone_id}
    existing = await col.find_one(query)
    if not existing:
        return None
    new_status = not existing.get("is_active", True)
    await col.update_one(query, {"$set": {"is_active": new_status, "updated_at": _now_iso()}})
    updated_doc = await col.find_one(query)
    return _format_zone(updated_doc) if updated_doc else None


async def delete_delivery_zone(zone_id: str) -> bool:
    col = get_collection(DELIVERY_ZONES_COLLECTION)
    query = {"_id": ObjectId(zone_id)} if ObjectId.is_valid(zone_id) else {"zone_code": zone_id}
    result = await col.delete_one(query)
    return result.deleted_count > 0


async def match_delivery_zone(location_text: str) -> dict[str, Any]:
    """
    Matches a user's location string against active delivery zones.
    Returns matched zone dict with fee and min days, or default fallback zone.
    """
    zones = await list_delivery_zones(active_only=True)
    if not zones:
        return {
            "matched": False,
            "zone": None,
            "delivery_fee": 0.0,
            "minimum_rental_days": 1,
            "message": "Default zone applied",
        }

    text = (location_text or "").strip().lower()
    if not text:
        default_zone = zones[0]
        return {
            "matched": True,
            "zone": default_zone,
            "delivery_fee": default_zone["delivery_fee"],
            "minimum_rental_days": default_zone["minimum_rental_days"],
            "message": f"Defaulted to {default_zone['name']}",
        }

    best_match = None
    highest_score = 0
    for zone in zones:
        coverage = (zone.get("coverage_areas") or "").lower()
        keywords = [k.strip() for k in coverage.replace(",", ";").split(";") if k.strip()]
        for kw in keywords:
            if kw and kw in text:
                score = len(kw)
                if score > highest_score:
                    highest_score = score
                    best_match = zone

    if best_match:
        return {
            "matched": True,
            "zone": best_match,
            "delivery_fee": best_match["delivery_fee"],
            "minimum_rental_days": best_match["minimum_rental_days"],
            "message": f"Matched {best_match['name']}",
        }

    default_zone = zones[0]
    return {
        "matched": False,
        "zone": default_zone,
        "delivery_fee": default_zone["delivery_fee"],
        "minimum_rental_days": default_zone["minimum_rental_days"],
        "message": f"No direct match. Defaulted to {default_zone['name']}",
    }
