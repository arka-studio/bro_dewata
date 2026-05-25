import asyncio
import json
from app.core.database import connect_to_mongo, close_mongo_connection
from app.main import _diverse_popular_properties

async def main():
    await connect_to_mongo()
    props = await _diverse_popular_properties(limit=6)
    for p in props:
        tp = p.get('tipe_produk') or 'destination'
        href = f"/destinations/{tp.replace('_', '-')}" if tp != "destination" else f"/products?category_id=all"
        print(f"NAME: {p.get('nama_tempat')}")
        print(f"TIPE_PRODUK: {p.get('tipe_produk')}")
        print(f"HREF: {href}")
        print("---")
    await close_mongo_connection()

if __name__ == "__main__":
    asyncio.run(main())
