"""
Bro Dewata — Seed Script for Rental Delivery Zones
====================================================
Populates MongoDB `delivery_zones` collection with standard Bali zones.

Usage:
    python -m scripts.seed_rental_delivery_zones
"""

import asyncio
import sys
from pathlib import Path

# Add project root to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.database import connect_to_mongo, close_mongo_connection
from app.services.rental_delivery_zone_service import seed_default_delivery_zones


async def main():
    print("Connecting to MongoDB...")
    await connect_to_mongo()
    try:
        print("Seeding rental delivery zones...")
        zones = await seed_default_delivery_zones(force=True)
        print(f"Successfully seeded {len(zones)} delivery zones:")
        for z in zones:
            print(f"  - {z['name']} | Fee: ${z['delivery_fee']} | Min Days: {z['minimum_rental_days']}")
    finally:
        await close_mongo_connection()


if __name__ == "__main__":
    asyncio.run(main())
