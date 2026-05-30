import asyncio
from app.core.database import connect_to_mongo, get_collection

async def main():
    await connect_to_mongo()
    col = get_collection("master_categories")
    docs = await col.find().to_list(100)
    for doc in docs:
        print(doc)

if __name__ == "__main__":
    asyncio.run(main())
