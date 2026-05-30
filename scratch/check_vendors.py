import asyncio
from app.core.database import connect_to_mongo, get_collection

async def main():
    await connect_to_mongo()
    col = get_collection("vendors")
    docs = await col.find().to_list(100)
    for d in docs:
        print(f"SLUG: {d.get('slug')}, TYPE: {d.get('vendor_type')}, ID: {d.get('_id')}")

if __name__ == "__main__":
    asyncio.run(main())
