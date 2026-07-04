import asyncio
from bson import ObjectId
from app.core.database import get_collection, connect_to_mongo
from app.services.booking_service import BookingService

async def main():
    await connect_to_mongo()
    driver_id = "6a46302045f5dc46729a72bc" # Alam
    print("--- DASHBOARD DATA ---")
    dash = await BookingService.get_driver_dashboard(driver_id)
    import json
    print(json.dumps(dash, indent=2))

    print("\n--- DRIVER JOBS ---")
    jobs = await BookingService.get_driver_jobs(driver_id)
    print(json.dumps(jobs, indent=2))

if __name__ == "__main__":
    asyncio.run(main())
