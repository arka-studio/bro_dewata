"""
MongoDB Atlas connection manager (motor – async driver).

Usage
-----
Call `connect_to_mongo()` on startup and `close_mongo_connection()` on
shutdown (both are wired into the FastAPI lifespan in main.py).

Anywhere in the app use:
    from app.core.database import get_database
    db = get_database()
"""

import logging

from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase

from app.core.config import settings
from app.core import public_footer_patch as _public_footer_patch  # noqa: F401

logger = logging.getLogger(__name__)

# Module-level singletons
_client: AsyncIOMotorClient | None = None
_database: AsyncIOMotorDatabase | None = None


async def init_cache_indexes() -> None:
    """Create indexes for caching collections, including TTL indexes."""
    import pymongo
    try:
        # 1. Place cache indexes
        place_col = get_collection("google_place_cache")
        await place_col.create_index("place_id", unique=True)
        await place_col.create_index([("location", pymongo.GEOSPHERE)])
        await place_col.create_index("expires_at", expireAfterSeconds=0)

        # 2. Route cache indexes
        route_col = get_collection("google_route_cache")
        await route_col.create_index("route_hash", unique=True)
        await route_col.create_index("pickup.place_id")
        await route_col.create_index("destination.place_id")
        await route_col.create_index("expires_at", expireAfterSeconds=0)

        # 3. Stop cache indexes
        stop_col = get_collection("google_route_stop_cache")
        await stop_col.create_index([("route_hash", 1), ("category", 1)], unique=True)
        await stop_col.create_index("expires_at", expireAfterSeconds=0)

        logger.info("MongoDB cache indexes initialized.")
    except Exception as e:
        logger.error("Failed to initialize MongoDB cache indexes: %s", e)


async def init_payment_indexes() -> None:
    """Create gateway-neutral payment indexes safely and idempotently."""
    try:
        from app.services.payment_index_migration import ensure_multi_gateway_payment_indexes

        await ensure_multi_gateway_payment_indexes()

        payments = get_collection("payments")
        await payments.create_index("payment_code", unique=True)
        await payments.create_index("status")
        await payments.create_index("source.module")
        await payments.create_index("source.id")
        await payments.create_index("selected_payment_method")
        await payments.create_index("created_at")

        logger.info("MongoDB payment indexes initialized.")
    except Exception as e:
        logger.error("Failed to initialize MongoDB payment indexes: %s", e)


async def init_image_variant_indexes() -> None:
    """Create the idempotent on-demand image variant queue indexes."""
    try:
        from app.services.image_variant_service import ensure_image_variant_indexes

        await ensure_image_variant_indexes()
        logger.info("MongoDB image variant queue indexes initialized.")
    except Exception as e:
        # The feature is disabled by default, so startup should not fail if an
        # older MongoDB role cannot create indexes. The worker will log the same
        # configuration issue when the feature is enabled.
        logger.error("Failed to initialize image variant queue indexes: %s", e)


async def connect_to_mongo() -> None:
    """Open the MongoDB connection pool."""
    global _client, _database
    logger.info("Connecting to MongoDB Atlas…")
    _client = AsyncIOMotorClient(
        settings.MONGO_URI,
        serverSelectionTimeoutMS=5_000,
    )
    _database = _client[settings.MONGO_DB_NAME]

    # Verify connectivity
    await _client.admin.command("ping")
    logger.info("MongoDB Atlas connected → database: '%s'", settings.MONGO_DB_NAME)

    # Initialize application indexes.
    await init_cache_indexes()
    await init_payment_indexes()
    await init_image_variant_indexes()


async def close_mongo_connection() -> None:
    """Close the MongoDB connection pool."""
    global _client
    if _client:
        _client.close()
        logger.info("MongoDB connection closed.")


def get_database() -> AsyncIOMotorDatabase:
    """Return the active database instance (raises if not connected)."""
    if _database is None:
        raise RuntimeError(
            "Database not initialised. "
            "Ensure connect_to_mongo() is called during app startup."
        )
    return _database


def get_collection(name: str):
    """Shorthand helper – returns a named collection from the active DB."""
    return get_database()[name]
