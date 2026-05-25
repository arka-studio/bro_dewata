import asyncio
import json
from app.main import _diverse_popular_properties, app

async def test():
    async with app.router.lifespan_context(app):
        props = await _diverse_popular_properties(limit=6)
        res = []
        for p in props:
            res.append({'nama': p.get('nama_tempat') or p.get('name'), 'tipe': p.get('tipe_produk')})
        print(json.dumps(res, indent=2))

asyncio.run(test())
