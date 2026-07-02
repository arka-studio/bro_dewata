import logging
import math
from app.core.database import get_collection
from app.services.pricing_engine import PricingEngine

logger = logging.getLogger(__name__)

ROUNDING_UNIT = 50000
RESTAURANT_STOP_FEE = 50000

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
                "min_charge": 200000.0
            }
        },
        "capacity": {
            "max_pax": 4,
            "max_luggage": 2
        },
        "sort_order": 0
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
                "min_charge": 300000.0
            }
        },
        "capacity": {
            "max_pax": 6,
            "max_luggage": 4
        },
        "sort_order": 1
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
                "min_charge": 500000.0
            }
        },
        "capacity": {
            "max_pax": 4,
            "max_luggage": 3
        },
        "sort_order": 2
    }
]


class AirportTransferPricingService:
    """
    Handlesdynamic pricing calculations for Airport Transfer options, 
    matching route travel distance against active vehicle master_tiers.
    """

    @staticmethod
    async def get_active_tiers() -> list[dict]:
        """Fetch active vehicle tiers from MongoDB, falling back to static structures if empty."""
        try:
            col = get_collection("master_tiers")
            db_tiers = await col.find({"is_active": {"$ne": False}}).to_list(length=100)
            if db_tiers:
                # Map standard fallbacks for missing capacity or sorting configurations
                for t in db_tiers:
                    t_id = str(t.get("id") or t.get("id_slug") or t.get("_id")).lower()
                    
                    # Ensure capacity fields
                    if "capacity" not in t or not t["capacity"]:
                        if "standart" in t_id or "standard" in t_id:
                            t["capacity"] = {"max_pax": 4, "max_luggage": 2}
                        elif "premium" in t_id:
                            t["capacity"] = {"max_pax": 6, "max_luggage": 4}
                        elif "luxury" in t_id:
                            t["capacity"] = {"max_pax": 4, "max_luggage": 3}
                        else:
                            t["capacity"] = {"max_pax": 4, "max_luggage": 2}

                    # Ensure standard pricing structure is clean
                    if "pricing" not in t or "distance" not in t["pricing"]:
                        # Pull pricing fallback
                        match = next((f for f in FALLBACK_TIERS if f["id"] == t_id), FALLBACK_TIERS[0])
                        t["pricing"] = match["pricing"]

                return db_tiers
        except Exception as e:
            logger.error("Failed to query master_tiers collection: %s", e)

        return FALLBACK_TIERS

    @staticmethod
    def calculate_price_breakdown(tier: dict, distance_meters: int, has_restaurant_stop: bool) -> dict:
        """Compute the dynamic distance pricing breakdown, adding extra stop fees, and rounding up to the nearest 50,000."""
        pricing_dist = tier.get("pricing", {}).get("distance", {})
        
        base_price = float(pricing_dist.get("base_price", 100000.0))
        price_per_km = float(pricing_dist.get("price_per_km", 9000.0))
        min_charge = float(pricing_dist.get("min_charge", 200000.0))
        currency = tier.get("pricing", {}).get("currency", "IDR")

        distance_km = distance_meters / 1000.0
        
        # FR-05 base calculations via PricingEngine helper
        raw_price = PricingEngine.calculate_airport_transfer(
            base_price=base_price,
            distance_km=distance_km,
            price_per_km=price_per_km,
            min_charge=min_charge
        )

        restaurant_stop_fee = float(RESTAURANT_STOP_FEE) if has_restaurant_stop else 0.0
        subtotal = raw_price + restaurant_stop_fee

        # Round up final to nearest 50,000 IDR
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
            "currency": currency
        }
