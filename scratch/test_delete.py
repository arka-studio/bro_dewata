import asyncio
from app.core.database import connect_to_mongo, get_collection

async def main():
    await connect_to_mongo()
    col = get_collection("master_tiers")
    
    # Check standard first
    doc_before = await col.find_one({"id": "standard"})
    print("Before delete:", doc_before)
    
    # Try deleting it
    res = await col.delete_one({"id": "standard"})
    print("Deleted count:", res.deleted_count)
    
    doc_after = await col.find_one({"id": "standard"})
    print("After delete:", doc_after)

if __name__ == "__main__":
    asyncio.run(main())
