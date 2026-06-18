"""Reset image-related fields in the MongoDB `properties` collection.

This script intentionally does NOT modify the `source` field because it contains
important Google Maps discovery metadata such as place_id, types, ratings, grid
information, and maps URLs.

Usage:
    python scripts/reset_property_images.py --dry-run
    python scripts/reset_property_images.py --execute

Environment variables are loaded from the project root `.env` file:
    MONGO_URI
    MONGO_DB_NAME
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pymongo import MongoClient
from pymongo.collection import Collection
from pymongo.errors import PyMongoError


PROJECT_ROOT = Path(__file__).resolve().parents[1]
ENV_PATH = PROJECT_ROOT / ".env"
COLLECTION_NAME = "properties"


IMAGE_DATA_FILTER: dict[str, Any] = {
    "$or": [
        {"images.0": {"$exists": True}},
        {"cover_url": {"$exists": True, "$ne": ""}},
        {"image_attributions.0": {"$exists": True}},
        {"enrichment.image_count": {"$exists": True, "$ne": 0}},
        {"enrichment.image_status": {"$exists": True, "$ne": "pending"}},
        {"enrichment.image_generated_at": {"$exists": True, "$ne": None}},
        {"enrichment.image_provider": {"$exists": True, "$ne": None}},
        {"enrichment.image_source_mode": {"$exists": True, "$ne": None}},
    ]
}


def load_dotenv_file(env_path: Path) -> None:
    """Load simple KEY=VALUE entries from a .env file into os.environ.

    Existing environment variables are not overwritten. This avoids adding a new
    runtime dependency just for this maintenance script.
    """
    if not env_path.exists():
        return

    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()

        if not line or line.startswith("#") or "=" not in line:
            continue

        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")

        if key and key not in os.environ:
            os.environ[key] = value


def load_config() -> tuple[str, str]:
    load_dotenv_file(ENV_PATH)

    mongo_uri = os.getenv("MONGO_URI")
    mongo_db_name = os.getenv("MONGO_DB_NAME")

    if not mongo_uri:
        raise RuntimeError(f"MONGO_URI tidak ditemukan. Cek file: {ENV_PATH}")

    if not mongo_db_name:
        raise RuntimeError(f"MONGO_DB_NAME tidak ditemukan. Cek file: {ENV_PATH}")

    return mongo_uri, mongo_db_name


def build_update_payload() -> dict[str, Any]:
    return {
        "$set": {
            "images": [],
            "cover_url": "",
            "image_attributions": [],
            "enrichment.image_count": 0,
            "enrichment.image_status": "pending",
            "enrichment.image_generated_at": None,
            "enrichment.image_provider": None,
            "enrichment.image_source_mode": None,
            "updated_at": datetime.now(timezone.utc),
        }
    }


def get_sample_documents(collection: Collection, limit: int = 5) -> list[dict[str, Any]]:
    projection = {
        "_id": 1,
        "slug": 1,
        "name": 1,
        "nama_tempat": 1,
        "images": 1,
        "cover_url": 1,
        "image_attributions": 1,
        "enrichment.image_count": 1,
        "enrichment.image_status": 1,
        "enrichment.image_provider": 1,
        "enrichment.image_source_mode": 1,
        "source": 1,
    }

    return list(
        collection.find(IMAGE_DATA_FILTER, projection)
        .sort("updated_at", -1)
        .limit(limit)
    )


def print_sample_documents(collection: Collection) -> None:
    samples = get_sample_documents(collection)

    if not samples:
        print("Sample docs   : tidak ada")
        return

    print("Sample docs   :")
    for doc in samples:
        enrichment = doc.get("enrichment") or {}
        images = doc.get("images") or []
        image_attributions = doc.get("image_attributions") or []
        source = doc.get("source") or {}

        label = doc.get("slug") or doc.get("name") or doc.get("nama_tempat") or doc["_id"]

        print(f"- {label}")
        print(f"  images count       : {len(images)}")
        print(f"  cover_url exists   : {bool(doc.get('cover_url'))}")
        print(f"  attributions count : {len(image_attributions)}")
        print(f"  image_count        : {enrichment.get('image_count')}")
        print(f"  image_status       : {enrichment.get('image_status')}")
        print(f"  image_provider     : {enrichment.get('image_provider')}")
        print(f"  image_source_mode  : {enrichment.get('image_source_mode')}")
        print(f"  source preserved   : {bool(source)}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Reset image-related data in MongoDB properties collection."
    )

    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--dry-run",
        action="store_true",
        help="Hitung dan tampilkan sample dokumen tanpa update database.",
    )
    mode.add_argument(
        "--execute",
        action="store_true",
        help="Jalankan update ke database.",
    )

    return parser.parse_args()


def main() -> int:
    args = parse_args()
    is_dry_run = not args.execute

    try:
        mongo_uri, mongo_db_name = load_config()

        client = MongoClient(mongo_uri, serverSelectionTimeoutMS=10_000)
        client.admin.command("ping")

        db = client[mongo_db_name]
        collection = db[COLLECTION_NAME]

        matched_count = collection.count_documents(IMAGE_DATA_FILTER)

        print("==========================================")
        print("Reset Property Image Data")
        print("==========================================")
        print(f"Env file      : {ENV_PATH}")
        print(f"Database      : {mongo_db_name}")
        print(f"Collection    : {COLLECTION_NAME}")
        print("Preserve source: True")
        print(f"Mode          : {'DRY RUN' if is_dry_run else 'EXECUTE'}")
        print(f"Matched docs  : {matched_count}")
        print("==========================================")

        print_sample_documents(collection)
        print("==========================================")

        if is_dry_run:
            print("Dry run only. Tidak ada dokumen yang diubah.")
            return 0

        if matched_count == 0:
            print("Tidak ada dokumen yang perlu diupdate.")
            return 0

        result = collection.update_many(IMAGE_DATA_FILTER, build_update_payload())
        remaining_count = collection.count_documents(IMAGE_DATA_FILTER)

        print("Update selesai.")
        print(f"Matched docs   : {result.matched_count}")
        print(f"Modified docs  : {result.modified_count}")
        print(f"Remaining docs : {remaining_count}")
        print("Field `source` tidak diubah oleh script ini.")

        return 0

    except PyMongoError as exc:
        print(f"MongoDB error: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
