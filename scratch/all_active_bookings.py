import asyncio
from bson import ObjectId
from app.core.database import get_collection, connect_to_mongo

async def main():
    await connect_to_mongo()
    bookings_col = get_collection("bookings")
    print("--- ALL PENDING/ACTIVE BOOKINGS IN DB ---")
    bookings = await bookings_col.find({"status": {"$nin": ["completed", "cancelled", "pending_payment"]}}).to_list(length=100)
    for b in bookings:
        print(f"Booking ID: {b.get('_id')}")
        print(f"  Booking Code: {b.get('booking_code')}")
        print(f"  Status: {b.get('status')}")
        print(f"  Driver ID: {b.get('driver_id')}")
        print(f"  Customer: {b.get('customer', {}).get('name')}")
        print(f"  Date: {b.get('request_details', {}).get('date') or b.get('schedule', {}).get('date')}")

if __name__ == "__main__":
    asyncio.run(main())
