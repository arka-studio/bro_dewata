import asyncio
from fastapi import Request
from app.main import index

class MockRequest:
    scope = {"type": "http"}

async def test():
    req = Request(scope={"type": "http", "path": "/", "headers": [], "query_string": b""})
    resp = await index(req)
    print(resp.body.decode('utf-8')[:2000])

asyncio.run(test())
