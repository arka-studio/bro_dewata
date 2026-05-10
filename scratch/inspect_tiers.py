import asyncio
import motor.motor_asyncio
from app.core.config import settings

async def inspect_tiers():
    client = motor.motor_asyncio.AsyncIOMotorClient(settings.MONGO_URI)
    db = client[settings.MONGO_DB_NAME]
    collection = db["master_tiers"]
    
    docs = await collection.find().to_list(length=10)
    for doc in docs:
        print(doc)
    client.close()

if __name__ == "__main__":
    asyncio.run(inspect_tiers())
