#!/usr/bin/env python3
"""
Import `properties` from another MongoDB database into the current Bro Dewata DB,
then normalize/generate compatibility fields used by frontend/admin.

This script is designed for manual VPS use.

Target DB is read from existing project env:
    MONGO_URI
    MONGO_DB_NAME

Source DB can be added to the same .env:
    SOURCE_MONGO_URI=...
    SOURCE_MONGO_DB_NAME=...

Then run:
    python scripts/import_properties_from_db.py --publish-policy all --apply
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from pymongo import ASCENDING, GEOSPHERE, MongoClient, UpdateOne

try:
    from app.core.config import settings
except Exception:  # pragma: no cover
    settings = None


BATCH_SIZE = 1000
PROJECT_ROOT = Path(__file__).resolve().parents[1]


def load_env_file() -> None:
    """Load .env into os.environ for SOURCE_* values not declared in pydantic settings."""
    env_path = PROJECT_ROOT / ".env"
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


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def env_first(*names: str, default: str = "") -> str:
    for name in names:
        value = os.getenv(name)
        if value not in (None, ""):
            return value.strip()
    return default


def setting_value(name: str, default: str = "") -> str:
    if settings is not None and hasattr(settings, name):
        return getattr(settings, name) or default
    return default


def target_mongo_uri() -> str:
    return env_first("TARGET_MONGO_URI", "MONGO_URI", default=setting_value("MONGO_URI"))


def target_db_name() -> str:
    return env_first("TARGET_MONGO_DB_NAME", "TARGET_DB_NAME", "MONGO_DB_NAME", default=setting_value("MONGO_DB_NAME", "bro_dewata"))


def source_mongo_uri() -> str:
    # If SOURCE_MONGO_URI is not set, default to target MONGO_URI for same-cluster imports.
    return env_first("SOURCE_MONGO_URI", "SOURCE_URI", default=target_mongo_uri())


def source_db_name() -> str:
    return env_first("SOURCE_MONGO_DB_NAME", "SOURCE_DB_NAME", "SOURCE_MONGO_DB", "SOURCE_DB", "SOURCE_PROPERTIES_DB_NAME")


def parse_args() -> argparse.Namespace:
    load_env_file()
    parser = argparse.ArgumentParser(
        description="Import and normalize MongoDB properties collection.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--source-uri", default=source_mongo_uri(), help="Defaults to SOURCE_MONGO_URI, or MONGO_URI for same cluster.")
    parser.add_argument("--source-db", default=source_db_name(), help="Defaults to SOURCE_MONGO_DB_NAME / SOURCE_DB_NAME / SOURCE_DB.")
    parser.add_argument("--source-collection", default=env_first("SOURCE_MONGO_COLLECTION", "SOURCE_COLLECTION", default="properties"))
    parser.add_argument("--target-uri", default=target_mongo_uri(), help="Defaults to existing MONGO_URI.")
    parser.add_argument("--target-db", default=target_db_name(), help="Defaults to existing MONGO_DB_NAME.")
    parser.add_argument("--target-collection", default=env_first("TARGET_MONGO_COLLECTION", "TARGET_COLLECTION", default="properties"))
    parser.add_argument(
        "--publish-policy",
        choices=["published-only", "all", "keep"],
        default=env_first("PROPERTIES_IMPORT_PUBLISH_POLICY", default="published-only"),
        help=(
            "Generate is_published. published-only=true only for status=published, "
            "all=true for every doc, keep leaves existing is_published values."
        ),
    )
    parser.add_argument("--skip-copy", action="store_true", help="Only normalize existing target collection; do not import from source.")
    parser.add_argument("--skip-backup", action="store_true", help="Drop/replace old target without backup. Not recommended.")
    parser.add_argument("--apply", action="store_true", help="Actually write changes. Without this, dry-run only.")
    parser.add_argument("--yes", action="store_true", help="Skip interactive confirmation.")
    return parser.parse_args()


def to_float(value: Any) -> float | None:
    try:
        if value in (None, ""):
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def normalize_lng_lat(value: Any) -> list[float] | None:
    """Normalize GeoJSON [lng, lat] or Google [lat, lng] into [lng, lat]."""
    if isinstance(value, dict):
        nested = normalize_lng_lat(value.get("coordinates"))
        if nested:
            return nested
        lat = to_float(value.get("lat") or value.get("latitude"))
        lng = to_float(value.get("lng") or value.get("longitude"))
        if lat is not None and lng is not None:
            return [lng, lat]
        return None

    if isinstance(value, (list, tuple)) and len(value) >= 2:
        first = to_float(value[0])
        second = to_float(value[1])
        if first is None or second is None:
            return None

        # Bali-biased detection first.
        if 114.0 <= first <= 116.6 and -9.9 <= second <= -7.1:
            return [first, second]
        if -9.9 <= first <= -7.1 and 114.0 <= second <= 116.6:
            return [second, first]

        # Generic fallback.
        if -180 <= first <= 180 and -90 <= second <= 90:
            return [first, second]
        if -90 <= first <= 90 and -180 <= second <= 180:
            return [second, first]
    return None


def extract_coordinates(doc: dict[str, Any]) -> list[float] | None:
    alamat = doc.get("alamat") if isinstance(doc.get("alamat"), dict) else {}
    for value in [
        doc.get("koordinat"),
        doc.get("coordinates"),
        doc.get("coordinate"),
        doc.get("location"),
        doc.get("geo"),
        alamat.get("coordinates"),
    ]:
        coords = normalize_lng_lat(value)
        if coords:
            return coords
    return None


def ensure_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def first_image(doc: dict[str, Any]) -> str:
    for item in ensure_list(doc.get("images")):
        if isinstance(item, str) and item.strip():
            return item.strip()
        if isinstance(item, dict):
            url = item.get("url") or item.get("src") or item.get("image_url")
            if isinstance(url, str) and url.strip():
                return url.strip()
    cover = doc.get("cover_url")
    return cover.strip() if isinstance(cover, str) and cover.strip() else ""


def default_status(doc: dict[str, Any]) -> str:
    status = doc.get("status")
    if isinstance(status, str) and status.strip():
        return status.strip()
    if doc.get("is_published") is True:
        return "published"
    return "draft"


def generated_is_published(doc: dict[str, Any], policy: str) -> bool | None:
    if policy == "keep":
        return doc.get("is_published") if isinstance(doc.get("is_published"), bool) else None
    if policy == "all":
        return True
    return default_status(doc).lower() in {"published", "publish", "active", "approved"}


def source_dict(doc: dict[str, Any]) -> dict[str, Any]:
    return doc.get("source") if isinstance(doc.get("source"), dict) else {}


def generated_rating(doc: dict[str, Any]) -> float:
    # New schema stores rating in source.rating; this mirrors it to top-level rating.
    rating = to_float(source_dict(doc).get("rating"))
    if rating is not None:
        return rating
    rating = to_float(doc.get("rating"))
    return rating if rating is not None else 0.0


def generated_user_ratings_total(doc: dict[str, Any]) -> int:
    value = to_float(source_dict(doc).get("user_ratings_total") or doc.get("user_ratings_total"))
    return int(value or 0)


def build_normalization_update(doc: dict[str, Any], publish_policy: str) -> dict[str, Any]:
    now = now_utc()
    coords = extract_coordinates(doc)
    source = source_dict(doc)
    enrichment = doc.get("enrichment") if isinstance(doc.get("enrichment"), dict) else {}
    meta_data = doc.get("meta_data") if isinstance(doc.get("meta_data"), dict) else {}

    name = doc.get("nama_tempat") or doc.get("name") or doc.get("slug") or "Destination"
    category = doc.get("tipe_produk") or doc.get("category_id") or source.get("primary_type") or "destination"

    set_values: dict[str, Any] = {
        "status": default_status(doc),
        "nama_tempat": name,
        "name": doc.get("name") or name,
        "tipe_produk": category,
        "category_id": doc.get("category_id") or category,
        "alamat": doc.get("alamat") if isinstance(doc.get("alamat"), dict) else {},
        "images": ensure_list(doc.get("images")),
        "cover_url": first_image(doc),
        "jalur_wisata": doc.get("jalur_wisata") or "",
        "konten_halaman_website": doc.get("konten_halaman_website") or "",
        "faqs": ensure_list(doc.get("faqs")),
        "meta_data": {
            "title": meta_data.get("title") or name,
            "description": meta_data.get("description") or "",
        },
        "mandatory_lock": bool(doc.get("mandatory_lock", False)),
        "rating": generated_rating(doc),
        "user_ratings_total": generated_user_ratings_total(doc),
        "source": source,
        "enrichment": {
            "content_status": enrichment.get("content_status") or "pending",
            "image_status": enrichment.get("image_status") or "pending",
            "faq_status": enrichment.get("faq_status") or "pending",
            "meta_status": enrichment.get("meta_status") or "pending",
            "route_status": enrichment.get("route_status") or "pending",
            "generated_by": enrichment.get("generated_by"),
            "generated_at": enrichment.get("generated_at"),
        },
        "updated_at": now,
    }

    if doc.get("created_at") is None:
        set_values["created_at"] = now

    is_published = generated_is_published(doc, publish_policy)
    if is_published is not None:
        set_values["is_published"] = is_published

    if coords:
        set_values["coordinates"] = coords
        set_values["koordinat"] = {"type": "Point", "coordinates": coords}
        set_values["location"] = {"type": "Point", "coordinates": coords}

    return {"$set": set_values}


def batched(iterable: Iterable[dict[str, Any]], batch_size: int = BATCH_SIZE):
    batch: list[dict[str, Any]] = []
    for item in iterable:
        batch.append(item)
        if len(batch) >= batch_size:
            yield batch
            batch = []
    if batch:
        yield batch


def count_duplicate_slugs(collection) -> list[dict[str, Any]]:
    return list(collection.aggregate([
        {"$group": {"_id": "$slug", "count": {"$sum": 1}}},
        {"$match": {"_id": {"$ne": None}, "count": {"$gt": 1}}},
        {"$sort": {"count": -1}},
        {"$limit": 20},
    ]))


def print_plan(args: argparse.Namespace, source_count: int, target_count: int) -> None:
    print("\n=== IMPORT PLAN ===")
    print(f"Source URI: {'set' if args.source_uri else 'missing'}")
    print(f"Source: {args.source_db}.{args.source_collection} ({source_count:,} docs)")
    print(f"Target URI: {'set' if args.target_uri else 'missing'}")
    print(f"Target: {args.target_db}.{args.target_collection} ({target_count:,} current docs)")
    print(f"Publish policy: {args.publish_policy}")
    print(f"Mode: {'APPLY' if args.apply else 'DRY-RUN'}")
    print("Action: normalize existing target only" if args.skip_copy else "Action: import source -> temp -> normalize -> backup old -> swap")


def confirm_or_exit(args: argparse.Namespace) -> None:
    if not args.apply or args.yes:
        return
    answer = input("\nType IMPORT to continue: ").strip()
    if answer != "IMPORT":
        print("Aborted.")
        sys.exit(1)


def create_indexes(collection) -> None:
    collection.create_index([("koordinat", GEOSPHERE)], name="koordinat_2dsphere")
    collection.create_index([("slug", ASCENDING)], name="slug_unique", unique=True)
    collection.create_index([("status", ASCENDING)], name="status_idx")
    collection.create_index([("is_published", ASCENDING)], name="is_published_idx")
    collection.create_index([("tipe_produk", ASCENDING)], name="tipe_produk_idx")
    collection.create_index([("category_id", ASCENDING)], name="category_id_idx")
    collection.create_index([("source.place_id", ASCENDING)], name="source_place_id_idx", sparse=True)
    collection.create_index([("source.primary_type", ASCENDING)], name="source_primary_type_idx", sparse=True)


def normalize_collection(collection, publish_policy: str) -> int:
    total = 0
    # Atlas shared tiers do not allow noCursorTimeout cursors, so use normal cursors.
    cursor = collection.find({}).batch_size(BATCH_SIZE)
    try:
        for docs in batched(cursor):
            operations = [UpdateOne({"_id": doc["_id"]}, build_normalization_update(doc, publish_policy)) for doc in docs]
            if operations:
                collection.bulk_write(operations, ordered=False)
                total += len(operations)
                print(f"Normalized {total:,} docs...", end="\r")
    finally:
        cursor.close()
    print(f"Normalized {total:,} docs.     ")
    return total


def sample_projection() -> dict[str, int]:
    return {
        "_id": 0,
        "slug": 1,
        "nama_tempat": 1,
        "status": 1,
        "is_published": 1,
        "rating": 1,
        "source.rating": 1,
        "koordinat": 1,
        "cover_url": 1,
    }


def main() -> None:
    args = parse_args()
    if not args.target_uri:
        raise SystemExit("Target MONGO_URI is empty. Existing .env must contain MONGO_URI.")
    if not args.skip_copy and not args.source_db:
        raise SystemExit("Source DB is empty. Add SOURCE_MONGO_DB_NAME=your_source_db to .env or pass --source-db.")

    target_client = MongoClient(args.target_uri)
    target_client.admin.command("ping")
    target_db = target_client[args.target_db]
    target_collection = target_db[args.target_collection]
    target_count = target_collection.count_documents({})

    source_client = None
    source_collection = None
    source_count = 0
    if not args.skip_copy:
        source_client = MongoClient(args.source_uri)
        source_client.admin.command("ping")
        source_collection = source_client[args.source_db][args.source_collection]
        source_count = source_collection.count_documents({})

    print_plan(args, source_count, target_count)
    if not args.apply:
        if source_collection is not None:
            dupes = count_duplicate_slugs(source_collection)
            if dupes:
                print("\nWARNING duplicate slugs in source:")
                for item in dupes[:10]:
                    print(f"- {item['_id']}: {item['count']}")
        print("\nDry-run only. Add --apply to execute.")
        return

    confirm_or_exit(args)

    if args.skip_copy:
        print("Normalizing existing target collection...")
        normalize_collection(target_collection, args.publish_policy)
        print("Creating indexes...")
        create_indexes(target_collection)
        print("Done.")
        return

    assert source_collection is not None
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    temp_name = f"{args.target_collection}_import_tmp_{timestamp}"
    backup_name = f"{args.target_collection}_backup_{timestamp}"
    temp_collection = target_db[temp_name]

    print(f"Creating temp collection: {temp_name}")
    temp_collection.drop()

    copied = 0
    # Atlas shared tiers do not allow noCursorTimeout cursors, so use normal cursors.
    cursor = source_collection.find({}).batch_size(BATCH_SIZE)
    try:
        for docs in batched(cursor):
            temp_collection.insert_many(docs, ordered=False)
            copied += len(docs)
            print(f"Copied {copied:,}/{source_count:,} docs...", end="\r")
    finally:
        cursor.close()
    print(f"Copied {copied:,}/{source_count:,} docs.     ")

    dupes = count_duplicate_slugs(temp_collection)
    if dupes:
        print("\nERROR duplicate slugs found in source. Temp collection kept for inspection:", temp_name)
        for item in dupes[:20]:
            print(f"- {item['_id']}: {item['count']}")
        sys.exit(1)

    normalize_collection(temp_collection, args.publish_policy)
    print("Creating indexes on temp collection...")
    create_indexes(temp_collection)

    if target_count and not args.skip_backup:
        print(f"Backing up old target collection to: {backup_name}")
        target_collection.rename(backup_name, dropTarget=False)
    elif target_count and args.skip_backup:
        print("Dropping old target collection without backup because --skip-backup was used.")
        target_collection.drop()

    print(f"Renaming temp collection to target: {args.target_collection}")
    temp_collection.rename(args.target_collection, dropTarget=False)

    final_collection = target_db[args.target_collection]
    print("\n=== DONE ===")
    print(f"Imported properties: {final_collection.count_documents({}):,}")
    if target_count and not args.skip_backup:
        print(f"Backup collection: {backup_name}")
    print("Sample:")
    print(final_collection.find_one({}, sample_projection()))


if __name__ == "__main__":
    main()
