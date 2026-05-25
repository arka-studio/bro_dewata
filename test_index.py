import asyncio
from fastapi import Request
from app.main import index
from app.core.database import connect_to_mongo, close_mongo_connection

class MockRequest:
    scope = {"type": "http"}

async def test_index():
    await connect_to_mongo()
    try:
        response = await index(MockRequest())
        context = response.context
        for d in context.get("destinations", []):
            print(f"NAME: {d.get('name')}")
            print(f"HREF: {d.get('href')}")
            print("---")
    except Exception as e:
        print("ERROR:", e)
    await close_mongo_connection()

if __name__ == "__main__":
    asyncio.run(test_index())
