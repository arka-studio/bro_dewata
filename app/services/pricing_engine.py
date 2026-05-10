from typing import Optional, List
from app.core.database import get_collection
from datetime import datetime

class PricingEngine:
    """
    The Brain: Handles all dynamic pricing calculations for Bro Dewata.
    """

    @staticmethod
    def calculate_airport_transfer(base_price: float, distance_km: float, price_per_km: float, min_charge: float) -> float:
        """
        FR-05: Airport Transfer Calculation
        Formula: max(Base Price + (Distance KM * Price Per KM), Min Charge)
        """
        calculated = base_price + (distance_km * price_per_km)
        return float(max(calculated, min_charge))

    @staticmethod
    def calculate_charter(package_price: float, overtime_hours: float, overtime_rate: float, out_of_town_surcharge: float = 0.0) -> float:
        """
        FR-06: Charter Pricing Calculation
        Formula: Package Price + (Overtime * Overtime Rate) + Out of Town Surcharge
        """
        overtime_cost = max(0.0, overtime_hours) * overtime_rate
        return float(package_price + overtime_cost + out_of_town_surcharge)

    @staticmethod
    def calculate_attraction(adult_price: float, child_price: float, adult_pax: int, child_pax: int, min_pax: int = 1) -> float:
        """
        FR-07: Attraction Pricing Calculation
        Formula: Based on Pax with minimum booking requirement.
        """
        total_pax = adult_pax + child_pax
        
        # If below minimum, we charge the gap using adult price as base
        gap_charge = 0.0
        if total_pax < min_pax:
            gap_charge = (min_pax - total_pax) * adult_price
            
        return float((adult_pax * adult_price) + (child_pax * child_price) + gap_charge)

class DistanceService:
    """
    FR-08: Distance Caching Service
    Manages route distances using MongoDB as a cache layer for Mapbox API.
    """

    @staticmethod
    async def get_distance(origin: str, destination: str) -> float:
        """
        Check cache before calling Mapbox API.
        """
        collection = get_collection("distance_cache")
        # Normalize key: lower case and remove spaces
        cache_key = f"{origin.lower().strip()}_{destination.lower().strip()}".replace(" ", "_")
        
        cached = await collection.find_one({"_id": cache_key})
        if cached:
            return cached["distance_km"]
        
        # If not in cache, fetch from Mapbox (Mocking for now)
        distance_km = await DistanceService._fetch_from_mapbox(origin, destination)
        
        # Store in cache
        await collection.update_one(
            {"_id": cache_key},
            {
                "$set": {
                    "origin": origin,
                    "destination": destination,
                    "distance_km": distance_km,
                    "updated_at": datetime.now()
                }
            },
            upsert=True
        )
        
        return distance_km

    @staticmethod
    async def _fetch_from_mapbox(origin: str, destination: str) -> float:
        """
        Placeholder for Mapbox Matrix API call.
        """
        # TODO: Implement actual Mapbox SDK/HTTP call
        # Mock distance for development
        return 15.5
