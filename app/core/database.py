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

logger = logging.getLogger(__name__)

# Module-level singletons
_client: AsyncIOMotorClient | None = None
_database: AsyncIOMotorDatabase | None = None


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
