import logging
import math

from app.core.database import get_collection
from app.services.pricing_engine import PricingEngine

logger = logging.getLogger(__name__)

ROUNDING_UNIT = 50000
RESTAURANT_STOP_FEE = 50000
DEFAULT_TIER_CAPACITY = {"max_pax": 4, "max_luggage": 2}
LEGACY_CAPACITY_BY_TIER = {
    "standart": {"max_pax": 4, "max_luggage": 2},
    "premium": {"max_pax": 6, "max_luggage": 4},
    "luxury": {"max_pax": 4, "max_luggage": 3},
}

# High-fidelity robust fallbacks for vehicle tiers in case DB is missing details
FALLBACK_TIERS = [
    {
        "id": "standart",
        "label": "Standard MPV",
        "description": "Toyota Avanza, Daihatsu Xenia, Suzuki Ertiga",
        "cover_url": "static/uploads/units/tier-standart-b04bf6.webp",
        "is_active": True,
        "pricing": {
            "currency": "IDR",
            "distance": {
                "base_price": 100000.0,
                "price_per_km": 9000.0,
                "min_charge": 200000.0,
            },
        },
        "capacity": {"max_pax": 4, "max_luggage": 2},
        "sort_order": 0,
    },
    {
        "id": "premium",
        "label": "Premium Van",
        "description": "Toyota Innova Reborn, Toyota Fortuner",
        "cover_url": "static/uploads/units/tier-premium-4c4d94.webp",
        "is_active": True,
        "pricing": {
            "currency": "IDR",
            "distance": {
                "base_price": 150000.0,
                "price_per_km": 12000.0,
                "min_charge": 300000.0,
            },
        },
        "capacity": {"max_pax": 6, "max_luggage": 4},
        "sort_order": 1,
    },
    {
        "id": "luxury",
        "label": "Luxury SUV",
        "description": "Toyota Alphard, Toyota Vellfire",
        "cover_url": "static/uploads/units/tier-luxury-66a6af.webp",
        "is_active": True,
        "pricing": {
            "currency": "IDR",
            "distance": {
                "base_price": 250000.0,
                "price_per_km": 18000.0,
                "min_charge": 500000.0,
            },
        },
        "capacity": {"max_pax": 4, "max_luggage": 3},
        "sort_order": 2,
    },
]


def _tier_key(tier: dict) -> str:
    value = str(tier.get("id") or tier.get("id_slug") or tier.get("_id") or "")
    key = value.strip().lower()
    return "standart" if key == "standard" else key


def resolve_tier_capacity(tier: dict) -> tuple[dict, str]:
    """Return normalized capacity and its source: stored, legacy, or default."""
    capacity = tier.get("capacity") or {}
    if not isinstance(capacity, dict):
        capacity = {}
    try:
        max_pax = int(capacity.get("max_pax"))
        max_luggage = int(capacity.get("max_luggage"))
        if max_pax >= 1 and max_luggage >= 0:
            return {"max_pax": max_pax, "max_luggage": max_luggage}, "stored"
    except (TypeError, ValueError):
        pass

    legacy = LEGACY_CAPACITY_BY_TIER.get(_tier_key(tier))
    if legacy:
        return dict(legacy), "legacy"
    return dict(DEFAULT_TIER_CAPACITY), "default"


class AirportTransferPricingService:
    """
    Handles dynamic pricing calculations for Airport Transfer options,
    matching route travel distance against active vehicle master_tiers.
    """

    @staticmethod
    async def get_active_tiers() -> list[dict]:
        """Fetch active vehicle tiers from MongoDB, falling back to static structures if empty."""
        try:
            col = get_collection("master_tiers")
            db_tiers = await col.find({"is_active": {"$ne": False}}).to_list(length=100)
            if db_tiers:
                for tier in db_tiers:
                    tier_id = _tier_key(tier)
                    capacity, capacity_source = resolve_tier_capacity(tier)
                    tier["capacity"] = capacity

                    if capacity_source == "legacy":
                        identity = (
                            {"_id": tier["_id"]}
                            if tier.get("_id") is not None
                            else {"id": tier.get("id")}
                        )
                        try:
                            await col.update_one(identity, {"$set": {"capacity": capacity}})
                            logger.info(
                                "Backfilled legacy capacity for master tier '%s'.",
                                tier_id,
                            )
                        except Exception as exc:
                            logger.warning(
                                "Could not persist legacy capacity for master tier '%s': %s",
                                tier_id,
                                exc,
                            )
                    elif capacity_source == "default":
                        logger.warning(
                            "Master tier '%s' has no valid capacity; using emergency default %s.",
                            tier_id or "unknown",
                            capacity,
                        )

                    pricing = tier.get("pricing") or {}
                    if not isinstance(pricing, dict):
                        pricing = {}
                    if not pricing.get("distance"):
                        match = next(
                            (fallback for fallback in FALLBACK_TIERS if fallback["id"] == tier_id),
                            FALLBACK_TIERS[0],
                        )
                        tier["pricing"] = match["pricing"]

                return db_tiers
        except Exception as exc:
            logger.error("Failed to query master_tiers collection: %s", exc)

        return FALLBACK_TIERS

    @staticmethod
    def calculate_price_breakdown(
        tier: dict,
        distance_meters: int,
        has_restaurant_stop: bool,
    ) -> dict:
        """Compute dynamic distance pricing, stop fees, and final rounding."""
        pricing_dist = tier.get("pricing", {}).get("distance", {})

        base_price = float(pricing_dist.get("base_price", 100000.0))
        price_per_km = float(pricing_dist.get("price_per_km", 9000.0))
        min_charge = float(pricing_dist.get("min_charge", 200000.0))
        currency = tier.get("pricing", {}).get("currency", "IDR")

        distance_km = distance_meters / 1000.0

        raw_price = PricingEngine.calculate_airport_transfer(
            base_price=base_price,
            distance_km=distance_km,
            price_per_km=price_per_km,
            min_charge=min_charge,
        )

        restaurant_stop_fee = float(RESTAURANT_STOP_FEE) if has_restaurant_stop else 0.0
        subtotal = raw_price + restaurant_stop_fee
        total = float(math.ceil(subtotal / ROUNDING_UNIT) * ROUNDING_UNIT)

        return {
            "base_price": base_price,
            "price_per_km": price_per_km,
            "distance_km": distance_km,
            "raw_price": raw_price,
            "min_charge": min_charge,
            "restaurant_stop_fee": restaurant_stop_fee,
            "subtotal": subtotal,
            "rounding_unit": float(ROUNDING_UNIT),
            "total": total,
            "currency": currency,
        }
