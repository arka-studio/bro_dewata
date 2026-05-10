"""
Bro Dewata — Database Seed Script
==================================
Populates MongoDB with:
  • 1 default admin user

Usage
-----
    python -m scripts.seed

Or with custom admin credentials:
    SEED_ADMIN_EMAIL=me@example.com SEED_ADMIN_PASSWORD=Secret123 \
        python -m scripts.seed

Idempotent: safe to run multiple times. Existing admin is skipped.
"""

import asyncio
import os
import sys
from datetime import datetime, timezone

# ── Make sure the project root is importable ──────────────────────────────────
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from motor.motor_asyncio import AsyncIOMotorClient
from app.core.config import settings
from app.core.security import hash_password

# ── Seed config (override via env vars) ───────────────────────────────────────
ADMIN_EMAIL    = os.getenv("SEED_ADMIN_EMAIL",    "admin@brodewata.com")
ADMIN_PASSWORD = os.getenv("SEED_ADMIN_PASSWORD", "BroAdmin@2026")
ADMIN_NAME     = os.getenv("SEED_ADMIN_NAME",     "Super Admin")

# ─────────────────────────────────────────────────────────────────────────────
# Seed helpers
# ─────────────────────────────────────────────────────────────────────────────

BOLD  = "\033[1m"
GREEN = "\033[92m"
CYAN  = "\033[96m"
RESET = "\033[0m"

def _ok(msg: str) -> None:
    print(f"  {GREEN}[OK]{RESET} {msg}")

def _info(msg: str) -> None:
    print(f"  {CYAN}[--]{RESET} {msg}")

async def seed_admin(db) -> None:
    print(f"\n{BOLD}[1/1] Admin user{RESET}")
    col = db["admin_users"]
    existing = await col.find_one({"email": ADMIN_EMAIL})
    if existing:
        _info(f"Admin '{ADMIN_EMAIL}' already exists — skipping.")
        return

    doc = {
        "email":           ADMIN_EMAIL,
        "hashed_password": hash_password(ADMIN_PASSWORD),
        "full_name":       ADMIN_NAME,
        "role":            "super_admin",
        "is_active":       True,
        "created_at":      datetime.now(timezone.utc),
        "updated_at":      datetime.now(timezone.utc),
    }
    await col.insert_one(doc)
    _ok(f"Created admin: {ADMIN_EMAIL}  (password: {ADMIN_PASSWORD})")

async def seed_all() -> None:
    print(f"\n{BOLD}Bro Dewata — Database Seed{RESET}")
    print(f"  Database : {settings.MONGO_DB_NAME}")

    client = AsyncIOMotorClient(settings.MONGO_URI, serverSelectionTimeoutMS=10_000)
    db     = client[settings.MONGO_DB_NAME]

    # Verify connectivity
    try:
        await client.admin.command("ping")
        _ok("MongoDB connected.")
    except Exception as e:
        print(f"  \033[91m[ERROR]\033[0m Connection failed: {e}")
        return

    await seed_admin(db)

    client.close()
    print(f"\n{GREEN}{BOLD}[DONE] Seed complete!{RESET}")
    print(f"\n  Admin login  : http://127.0.0.1:8000/admin/login")
    print(f"  Email        : {ADMIN_EMAIL}")
    print(f"  Password     : {ADMIN_PASSWORD}\n")

if __name__ == "__main__":
    asyncio.run(seed_all())
