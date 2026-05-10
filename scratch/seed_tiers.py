import asyncio
import motor.motor_asyncio
from app.core.config import settings

async def seed_tiers():
    client = motor.motor_asyncio.AsyncIOMotorClient(settings.MONGO_URI)
    db = client[settings.MONGO_DB_NAME]
    collection = db["master_tiers"]
    
    tiers = [
        {"_id": "standard", "label": "Standard", "description": "e.g. Avanza, Xenia, Ertiga", "is_active": True},
        {"_id": "premium", "label": "Premium", "description": "e.g. Innova, Fortuner, Pajero", "is_active": True},
        {"_id": "luxury", "label": "Luxury", "description": "e.g. Alphard, Vellfire, Hiace Luxury", "is_active": True}
    ]
    
    for tier in tiers:
        await collection.update_one(
            {"_id": tier["_id"]},
            {"$set": tier},
            upsert=True
        )
    print("Tiers seeded successfully!")
    client.close()

if __name__ == "__main__":
    asyncio.run(seed_tiers())
