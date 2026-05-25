"""Seed default pricing_options master data.

Usage:
    python -m scripts.seed_pricing_options
    python -m scripts.seed_pricing_options --force-active
"""

import asyncio
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from motor.motor_asyncio import AsyncIOMotorClient
from app.core.config import settings
from app.routes.admin_products import DEFAULT_PRICING_OPTIONS


async def seed(force_active: bool = False) -> None:
    client = AsyncIOMotorClient(settings.MONGO_URI, serverSelectionTimeoutMS=10_000)
    db = client[settings.MONGO_DB_NAME]
    await client.admin.command("ping")

    options = db["pricing_options"]
    pricing = db["pricing"]
    await options.create_index([("type", 1), ("value", 1)], unique=True)
    await pricing.create_index([("target.source", 1), ("target.slug", 1)])
    await pricing.create_index([("target.source", 1), ("target.slug", 1), ("slug", 1)], unique=True, sparse=True)
    await pricing.create_index([("is_active", 1)])
    await pricing.create_index([("sort_order", 1)])

    now = datetime.now(timezone.utc)
    total = 0
    for option_type, rows in DEFAULT_PRICING_OPTIONS.items():
        for index, (value, label, description) in enumerate(rows, start=1):
            set_data = {
                "label": label,
                "description": description,
                "sort_order": index,
                "updated_at": now,
            }
            if force_active:
                set_data["is_active"] = True
            await options.update_one(
                {"type": option_type, "value": value},
                {
                    "$set": set_data,
                    "$setOnInsert": {
                        "type": option_type,
                        "value": value,
                        "is_active": True,
                        "created_at": now,
                    },
                },
                upsert=True,
            )
            total += 1

    client.close()
    print(f"Seeded pricing_options: {total} defaults")


if __name__ == "__main__":
    asyncio.run(seed("--force-active" in sys.argv))
