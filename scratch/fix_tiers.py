import asyncio
import motor.motor_asyncio
from app.core.config import settings

async def fix_tiers():
    client = motor.motor_asyncio.AsyncIOMotorClient(settings.MONGO_URI)
    db = client[settings.MONGO_DB_NAME]
    collection = db["master_tiers"]
    
    docs = await collection.find().to_list(length=100)
    for doc in docs:
        if "id" not in doc:
            # If _id is a string, it's our slug. Copy it to 'id'
            if isinstance(doc["_id"], str):
                await collection.update_one(
                    {"_id": doc["_id"]},
                    {"$set": {"id": doc["_id"]}}
                )
                print(f"Fixed tier: {doc['_id']}")
    
    print("Tier IDs fixed!")
    client.close()

if __name__ == "__main__":
    asyncio.run(fix_tiers())
