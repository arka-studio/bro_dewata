#!/usr/bin/env python3
"""
Import `properties` from another MongoDB database into this project database,
then normalize/generate compatibility fields used by Bro Dewata frontend/admin.

Default behavior is safe:
- dry-run unless --apply is provided
- imports into a temporary collection first
- backs up the old target collection before replacing it
- creates useful indexes on the new collection

Example:
    python scripts/import_properties_from_db.py \
      --source-db source_database_name \
      --target-db bro_dewata \
      --publish-policy all \
      --apply
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timezone
from typing import Any, Iterable

from pymongo import ASCENDING, GEOSPHERE, MongoClient, UpdateOne
from pymongo.errors import DuplicateKeyError, OperationFailure

try:
    from app.core.config import settings
except Exception:  # pragma: no cover - fallback for unusual run context
    settings = None


BATCH_SIZE = 1000


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def env_or_settings(name: str, default: str = "") -> str:
    value = os.getenv(name)
    if value is not None:
        return value
    if settings is not None and hasattr(settings, name):
        return getattr(settings, name) or default
    return default


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Import and normalize MongoDB properties collection.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--source-uri", default=os.getenv("SOURCE_MONGO_URI") or env_or_settings("MONGO_URI"))
    parser.add_argument("--source-db", default=os.getenv("SOURCE_MONGO_DB_NAME") or "", help="Source database name. Required unless env SOURCE_MONGO_DB_NAME is set.")
    parser.add_argument("--source-collection", default="properties")
    parser.add_argument("--target-uri", default=env_or_settings("MONGO_URI"))
    parser.add_argument("--target-db", default=env_or_settings("MONGO_DB_NAME", "bro_dewata"))
    parser.add_argument("--target-collection", default="properties")
    parser.add_argument(
        "--publish-policy",
        choices=["published-only", "all", "keep"],
        default="published-only",
        help=(
            "How to generate is_published when missing. "
            "published-only=true only for status=published, all=true for every doc, keep does not set is_published."
        ),
    )
    parser.add_argument("--skip-copy", action="store_true", help="Only normalize existing target collection; do not import from source.")
    parser.add_argument("--skip-backup", action="store_true", help="Do not rename old target collection to backup before replace. Not recommended.")
    parser.add_argument("--drop-existing-backup", action="store_true", help="Drop backup collection if generated backup name already exists.")
    parser.add_argument("--apply", action="store_true", help="Actually write changes. Without this, the script only prints a dry-run plan.")
    parser.add_argument("--yes", action="store_true", help="Skip interactive confirmation when --apply is used.")
    return parser.parse_args()


def normalize_lng_lat(value: Any) -> list[float] | None:
    """Normalize GeoJSON [lng, lat] or Google style [lat, lng] into [lng, lat]."""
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
    candidates = [
        doc.get("koordinat"),
        doc.get("coordinates"),
        doc.get("coordinate"),
        doc.get("location"),
        doc.get("geo"),
        alamat.get("coordinates"),
    ]
    for value in candidates:
        coords = normalize_lng_lat(value)
        if coords:
            return coords
    return None


def to_float(value: Any) -> float | None:
    try:
        if value in (None, ""):
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def ensure_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def first_image(doc: dict[str, Any]) -> str:
    images = ensure_list(doc.get("images"))
    for item in images:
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
    status = default_status(doc).lower()
    return status in {"published", "publish", "active", "approved"}


def generated_rating(doc: dict[str, Any]) -> float:
    # Yes, rating already exists in source.rating in the new schema.
    # This denormalizes it to top-level rating for old frontend/admin code.
    rating = to_float((doc.get("source") or {}).get("rating") if isinstance(doc.get("source"), dict) else None)
    if rating is not None:
        return rating
    rating = to_float(doc.get("rating"))
    return rating if rating is not None else 0.0


def generated_user_ratings_total(doc: dict[str, Any]) -> int:
    source = doc.get("source") if isinstance(doc.get("source"), dict) else {}
    value = to_float(source.get("user_ratings_total") or doc.get("user_ratings_total"))
    return int(value or 0)


def build_normalization_update(doc: dict[str, Any], publish_policy: str) -> dict[str, Any]:
    now = now_utc()
    coords = extract_coordinates(doc)
    status = default_status(doc)
    source = doc.get("source") if isinstance(doc.get("source"), dict) else {}
    enrichment = doc.get("enrichment") if isinstance(doc.get("enrichment"), dict) else {}
    meta_data = doc.get("meta_data") if isinstance(doc.get("meta_data"), dict) else {}

    set_values: dict[str, Any] = {
        "status": status,
        "nama_tempat": doc.get("nama_tempat") or doc.get("name") or doc.get("slug") or "Destination",
        "name": doc.get("name") or doc.get("nama_tempat") or doc.get("slug") or "Destination",
        "tipe_produk": doc.get("tipe_produk") or doc.get("category_id") or source.get("primary_type") or "destination",
        "category_id": doc.get("category_id") or doc.get("tipe_produk") or source.get("primary_type") or "destination",
        "alamat": doc.get("alamat") if isinstance(doc.get("alamat"), dict) else {},
        "images": ensure_list(doc.get("images")),
        "cover_url": first_image(doc),
        "jalur_wisata": doc.get("jalur_wisata") or "",
        "konten_halaman_website": doc.get("konten_halaman_website") or "",
        "faqs": ensure_list(doc.get("faqs")),
        "meta_data": {
            "title": meta_data.get("title") or doc.get("nama_tempat") or doc.get("name") or "",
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
    batch = []
    for item in iterable:
        batch.append(item)
        if len(batch) >= batch_size:
            yield batch
            batch = []
    if batch:
        yield batch


def count_duplicate_slugs(collection) -> list[dict[str, Any]]:
    pipeline = [
        {"$group": {"_id": "$slug", "count": {"$sum": 1}}},
        {"$match": {"_id": {"$ne": None}, "count": {"$gt": 1}}},
        {"$sort": {"count": -1}},
        {"$limit": 20},
    ]
    return list(collection.aggregate(pipeline))


def confirm_or_exit(args: argparse.Namespace, source_count: int, target_count: int) -> None:
    print("\n=== IMPORT PLAN ===")
    print(f"Source: {args.source_db}.{args.source_collection} ({source_count:,} docs)")
    print(f"Target: {args.target_db}.{args.target_collection} ({target_count:,} current docs)")
    print(f"Publish policy: {args.publish_policy}")
    print(f"Mode: {'APPLY' if args.apply else 'DRY-RUN'}")
    if args.skip_copy:
        print("Action: normalize existing target collection only")
    else:
        print("Action: copy source -> temp collection -> normalize -> backup old target -> swap temp into target")

    if not args.apply:
        print("\nDry-run only. Add --apply to execute.")
        return

    if args.yes:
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
    cursor = collection.find({}, no_cursor_timeout=True)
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


def main() -> None:
    args = parse_args()
    if not args.target_uri:
        raise SystemExit("TARGET MONGO_URI is empty. Set MONGO_URI or pass --target-uri.")
    if not args.skip_copy and (not args.source_uri or not args.source_db):
        raise SystemExit("Source URI/DB is required. Pass --source-db or set SOURCE_MONGO_DB_NAME.")

    source_client = MongoClient(args.source_uri) if not args.skip_copy else None
    target_client = MongoClient(args.target_uri)

    source_collection = None
    if source_client is not None:
        source_collection = source_client[args.source_db][args.source_collection]
        source_client.admin.command("ping")
    target_client.admin.command("ping")
    target_db = target_client[args.target_db]
    target_collection = target_db[args.target_collection]

    source_count = source_collection.count_documents({}) if source_collection is not None else 0
    target_count = target_collection.count_documents({})
    confirm_or_exit(args, source_count, target_count)
    if not args.apply:
        if source_collection is not None:
            dupes = count_duplicate_slugs(source_collection)
            if dupes:
                print("\nWARNING: duplicate slugs in source:")
                for item in dupes[:10]:
                    print(f"- {item['_id']}: {item['count']}")
        return

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    if args.skip_copy:
        print("Normalizing existing target collection...")
        normalize_collection(target_collection, args.publish_policy)
        print("Creating indexes...")
        create_indexes(target_collection)
        print("Done.")
        return

    assert source_collection is not None
    temp_name = f"{args.target_collection}_import_tmp_{timestamp}"
    backup_name = f"{args.target_collection}_backup_{timestamp}"
    temp_collection = target_db[temp_name]

    print(f"Creating temp collection: {temp_name}")
    temp_collection.drop()

    copied = 0
    cursor = source_collection.find({}, no_cursor_timeout=True)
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
        print("\nERROR: duplicate slugs found in imported temp collection. Fix source data before swapping.")
        for item in dupes[:20]:
            print(f"- {item['_id']}: {item['count']}")
        print(f"Temp collection kept for inspection: {temp_name}")
        sys.exit(1)

    normalize_collection(temp_collection, args.publish_policy)
    print("Creating indexes on temp collection...")
    create_indexes(temp_collection)

    if target_count and not args.skip_backup:
        print(f"Backing up old target collection to: {backup_name}")
        if backup_name in target_db.list_collection_names():
            if args.drop_existing_backup:
                target_db[backup_name].drop()
            else:
                raise SystemExit(f"Backup collection already exists: {backup_name}")
        target_collection.rename(backup_name, dropTarget=False)
    elif target_count and args.skip_backup:
        print("Dropping old target collection without backup because --skip-backup was used.")
        target_collection.drop()

    print(f"Renaming temp collection to target: {args.target_collection}")
    temp_collection.rename(args.target_collection, dropTarget=False)

    final_count = target_db[args.target_collection].count_documents({})
    print("\n=== DONE ===")
    print(f"Imported properties: {final_count:,}")
    if target_count and not args.skip_backup:
        print(f"Backup collection: {backup_name}")
    print("Sample check:")
    sample = target_db[args.target_collection].find_one(
        {},
        {
            "_id": 0,
            "slug": 1,
            "nama_tempat": 1,
            "status": 1,
            "is_published": 1,
            "rating": 1,
            "source.rating": 1,
            "koordinat": 1,
            "cover_url": 1,
        },
    )
    print(sample)


if __name__ == "__main__":
    main()
