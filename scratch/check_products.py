import asyncio
from motor.motor_asyncio import AsyncIOMotorClient

async def check_products():
    client = AsyncIOMotorClient("mongodb://localhost:27017")
    db = client["bro_dewata"]
    products = await db["products"].find({}).to_list(length=100)
    for p in products:
        print(f"Slug: {p['slug']}, Published: {p.get('is_published')}")

if __name__ == "__main__":
    asyncio.run(check_products())
