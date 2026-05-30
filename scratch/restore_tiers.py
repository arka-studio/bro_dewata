import asyncio
from app.core.database import connect_to_mongo, get_collection

async def main():
    await connect_to_mongo()
    col = get_collection("master_tiers")
    
    # Check if standard exists
    exists = await col.find_one({"id": "standard"})
    if not exists:
        standard_doc = {
            "id": "standard",
            "label": "Standard",
            "description": "Avanza, Xenia, Ertiga",
            "is_active": True,
            "cover_url": "static/uploads/units/tier-standard-bd8b8a.webp",
            "pricing": {
                "currency": "IDR",
                "distance": {
                    "base_price": 100000.0,
                    "price_per_km": 9000.0,
                    "min_charge": 200000.0
                },
                "hourly": {
                    "price_6h": 450000.0,
                    "price_12h": 650000.0,
                    "overtime_per_hour": 75000.0
                }
            }
        }
        await col.insert_one(standard_doc)
        print("Restored standard tier successfully!")
    else:
        print("Standard tier already exists.")

if __name__ == "__main__":
    asyncio.run(main())
