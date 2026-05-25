import asyncio
import json
from app.core.database import get_collection, connect_to_mongo, close_mongo_connection

async def main():
    await connect_to_mongo()
    col = get_collection('properties')
    doc = await col.find_one({'tipe_produk': 'tourist_attraction'})
    if doc:
        doc['_id'] = str(doc.get('_id', ''))
    print(json.dumps(doc, indent=2, default=str))
    await close_mongo_connection()

if __name__ == "__main__":
    asyncio.run(main())
