#!/usr/bin/env python3
"""
Fix R2 image URLs already stored in MongoDB `properties` documents.

Use case:
The image worker accidentally saved the private R2 S3 API endpoint, for example:
    https://<account_id>.r2.cloudflarestorage.com/bro_dewata/gilimanuk-bay/1.webp

This script rewrites those DB URLs to a public base URL, for example:
    https://cdn.brodewata.com/bro_dewata/gilimanuk-bay/1.webp

It updates only MongoDB fields:
- images[]
- cover_url
- enrichment.image_items[].url
- optionally enrichment.image_items[].r2_key and enrichment.image_r2_prefix when prefix migration is requested

It does NOT move/copy/delete objects in R2. If you change the prefix from bro_dewata to properties,
make sure the objects already exist at the new R2 key path.

Safe default:
- Runs as DRY RUN unless --apply is provided.

Examples:
    python scripts/fix_r2_image_urls.py \
      --old-base https://2a296d92a335e1ecec760959a7e97179.r2.cloudflarestorage.com \
      --new-base https://cdn.brodewata.com

    python scripts/fix_r2_image_urls.py \
      --old-base https://2a296d92a335e1ecec760959a7e97179.r2.cloudflarestorage.com \
      --new-base https://cdn.brodewata.com \
      --slug gilimanuk-bay \
      --apply

    python scripts/fix_r2_image_urls.py \
      --old-base https://2a296d92a335e1ecec760959a7e97179.r2.cloudflarestorage.com \
      --new-base https://cdn.brodewata.com \
      --old-prefix bro_dewata \
      --new-prefix properties \
      --apply
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Tuple

from pymongo import MongoClient
from pymongo.collection import Collection
from pymongo.errors import PyMongoError


def load_dotenv(filepath: str = ".env") -> None:
    """Small .env loader without python-dotenv dependency."""
    if not os.path.exists(filepath):
        return

    with open(filepath, "r", encoding="utf-8") as f:
        for raw_line in f:
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip("'\"")
            if key and key not in os.environ:
                os.environ[key] = value


def clean_base_url(value: str) -> str:
    return value.strip().rstrip("/")


def clean_prefix(value: Optional[str]) -> str:
    if value is None:
        return ""
    return value.strip().strip("/")


def join_url(base_url: str, path: str) -> str:
    base_url = clean_base_url(base_url)
    path = path.strip("/")
    if not path:
        return base_url
    return f"{base_url}/{path}"


def get_nested(doc: Dict[str, Any], dotted_path: str, default: Any = None) -> Any:
    current: Any = doc
    for part in dotted_path.split("."):
        if not isinstance(current, dict) or part not in current:
            return default
        current = current[part]
    return current


def make_rewriter(old_base: str, new_base: str, old_prefix: str, new_prefix: str):
    old_base = clean_base_url(old_base)
    new_base = clean_base_url(new_base)
    old_prefix = clean_prefix(old_prefix)
    new_prefix = clean_prefix(new_prefix)

    old_full = join_url(old_base, old_prefix) if old_prefix else old_base
    new_full = join_url(new_base, new_prefix) if new_prefix else new_base

    def rewrite_url(value: Any) -> Any:
        if not isinstance(value, str) or not value:
            return value

        # Preferred exact-prefix rewrite, e.g.
        # https://old/bro_dewata/slug/1.webp -> https://new/bro_dewata/slug/1.webp
        if value == old_full or value.startswith(old_full + "/"):
            return new_full + value[len(old_full) :]

        # Fallback domain-only rewrite.
        if value == old_base or value.startswith(old_base + "/"):
            return new_base + value[len(old_base) :]

        return value

    def rewrite_r2_key(value: Any) -> Any:
        if not isinstance(value, str) or not value:
            return value
        if not old_prefix or old_prefix == new_prefix:
            return value
        if value == old_prefix:
            return new_prefix
        if value.startswith(old_prefix + "/"):
            return new_prefix + value[len(old_prefix) :]
        return value

    return rewrite_url, rewrite_r2_key, old_full, new_full


def build_query(args: argparse.Namespace) -> Dict[str, Any]:
    regex_old_base = args.old_base.replace(".", r"\.")

    query: Dict[str, Any] = {
        "$or": [
            {"images": {"$elemMatch": {"$regex": regex_old_base}}},
            {"cover_url": {"$regex": regex_old_base}},
            {"enrichment.image_items.url": {"$regex": regex_old_base}},
        ]
    }

    if args.slug:
        query = {"$and": [{"slug": args.slug}, query]}

    return query


def transform_doc(
    doc: Dict[str, Any],
    rewrite_url,
    rewrite_r2_key,
    old_prefix: str,
    new_prefix: str,
) -> Tuple[Dict[str, Any], Dict[str, Any], bool]:
    """Return ($set, $unset, changed)."""
    changed = False
    set_payload: Dict[str, Any] = {}
    unset_payload: Dict[str, Any] = {}

    images = doc.get("images")
    if isinstance(images, list):
        new_images = [rewrite_url(item) for item in images]
        if new_images != images:
            set_payload["images"] = new_images
            changed = True

    cover_url = doc.get("cover_url")
    new_cover_url = rewrite_url(cover_url)
    if new_cover_url != cover_url:
        set_payload["cover_url"] = new_cover_url
        changed = True

    image_items = get_nested(doc, "enrichment.image_items")
    if isinstance(image_items, list):
        new_items: List[Any] = []
        items_changed = False

        for item in image_items:
            if not isinstance(item, dict):
                new_items.append(item)
                continue

            new_item = dict(item)

            old_url = new_item.get("url")
            new_url = rewrite_url(old_url)
            if new_url != old_url:
                new_item["url"] = new_url
                items_changed = True

            old_key = new_item.get("r2_key")
            new_key = rewrite_r2_key(old_key)
            if new_key != old_key:
                new_item["r2_key"] = new_key
                items_changed = True

            new_items.append(new_item)

        if items_changed:
            set_payload["enrichment.image_items"] = new_items
            changed = True

    if old_prefix and new_prefix and old_prefix != new_prefix:
        current_prefix = get_nested(doc, "enrichment.image_r2_prefix")
        if current_prefix == old_prefix:
            set_payload["enrichment.image_r2_prefix"] = new_prefix
            changed = True

    if changed:
        set_payload["updated_at"] = datetime.now(timezone.utc)
        unset_payload["enrichment.public_url_fix_error"] = ""

    return set_payload, unset_payload, changed


def get_collection() -> Collection:
    uri = os.environ.get("MONGODB_URI") or os.environ.get("MONGO_URI")
    if not uri:
        raise RuntimeError("Missing MONGODB_URI or MONGO_URI in .env")

    db_name = os.environ.get("MONGODB_DB", "bro_dewata")
    collection_name = os.environ.get("MONGODB_COLLECTION", "properties")

    client = MongoClient(uri, serverSelectionTimeoutMS=15_000)
    client.admin.command("ping")
    print(f"Connected to MongoDB database={db_name} collection={collection_name}")
    return client[db_name][collection_name]


def iter_docs(collection: Collection, query: Dict[str, Any], limit: int) -> Iterable[Dict[str, Any]]:
    cursor = collection.find(
        query,
        {
            "slug": 1,
            "nama_tempat": 1,
            "images": 1,
            "cover_url": 1,
            "enrichment.image_items": 1,
            "enrichment.image_r2_prefix": 1,
        },
    ).sort([("updated_at", -1)])

    if limit > 0:
        cursor = cursor.limit(limit)

    yield from cursor


def main() -> int:
    load_dotenv()

    parser = argparse.ArgumentParser(description="Fix stored R2 image URLs in MongoDB properties documents.")
    parser.add_argument("--old-base", default=os.environ.get("FIX_R2_OLD_BASE_URL", ""), help="Old base URL to replace, usually https://<account>.r2.cloudflarestorage.com")
    parser.add_argument("--new-base", default=os.environ.get("FIX_R2_NEW_BASE_URL") or os.environ.get("R2_PUBLIC_BASE_URL", ""), help="New public base URL, for example https://cdn.brodewata.com or https://pub-xxxx.r2.dev")
    parser.add_argument("--old-prefix", default=os.environ.get("FIX_R2_OLD_PATH_PREFIX", os.environ.get("R2_PATH_PREFIX", "bro_dewata")), help="Old object path prefix, for example bro_dewata")
    parser.add_argument("--new-prefix", default=os.environ.get("FIX_R2_NEW_PATH_PREFIX", ""), help="New object path prefix. Leave empty to keep old-prefix.")
    parser.add_argument("--slug", default=os.environ.get("FIX_R2_SLUG", ""), help="Optional slug to update only one document")
    parser.add_argument("--limit", type=int, default=int(os.environ.get("FIX_R2_LIMIT", "0") or 0), help="Optional max documents to scan/update. 0 means no limit.")
    parser.add_argument("--apply", action="store_true", help="Actually write updates. Without this flag, script runs dry-run only.")
    args = parser.parse_args()

    args.old_base = clean_base_url(args.old_base)
    args.new_base = clean_base_url(args.new_base)
    args.old_prefix = clean_prefix(args.old_prefix)
    args.new_prefix = clean_prefix(args.new_prefix) or args.old_prefix
    args.slug = args.slug.strip()

    if not args.old_base:
        raise RuntimeError("--old-base is required")
    if not args.new_base:
        raise RuntimeError("--new-base is required. Use https://cdn.brodewata.com or your r2.dev URL.")

    rewrite_url, rewrite_r2_key, old_full, new_full = make_rewriter(
        args.old_base,
        args.new_base,
        args.old_prefix,
        args.new_prefix,
    )

    print("=" * 80)
    print("R2 image URL fixer")
    print(f"Mode       : {'APPLY' if args.apply else 'DRY RUN'}")
    print(f"Old base   : {args.old_base}")
    print(f"New base   : {args.new_base}")
    print(f"Old prefix : {args.old_prefix}")
    print(f"New prefix : {args.new_prefix}")
    print(f"Old full   : {old_full}")
    print(f"New full   : {new_full}")
    print(f"Slug filter: {args.slug or '-'}")
    print(f"Limit      : {args.limit or 'no limit'}")

    if args.old_prefix != args.new_prefix:
        print("WARNING: Prefix migration only updates MongoDB URLs/r2_key values.")
        print("         It does NOT move/copy objects in R2. Make sure objects exist at the new key path.")

    collection = get_collection()
    query = build_query(args)
    total_matching = collection.count_documents(query)
    print(f"Matching documents: {total_matching}")

    scanned = 0
    changed = 0
    written = 0
    errors = 0

    for doc in iter_docs(collection, query, args.limit):
        scanned += 1
        slug = doc.get("slug", "")
        set_payload, unset_payload, doc_changed = transform_doc(
            doc=doc,
            rewrite_url=rewrite_url,
            rewrite_r2_key=rewrite_r2_key,
            old_prefix=args.old_prefix,
            new_prefix=args.new_prefix,
        )

        if not doc_changed:
            continue

        changed += 1
        before_cover = doc.get("cover_url", "")
        after_cover = set_payload.get("cover_url", before_cover)
        print(f"[{changed}] {slug}: cover_url")
        print(f"    before: {before_cover}")
        print(f"    after : {after_cover}")

        if not args.apply:
            continue

        update_doc: Dict[str, Any] = {"$set": set_payload}
        if unset_payload:
            update_doc["$unset"] = unset_payload

        try:
            result = collection.update_one({"_id": doc["_id"]}, update_doc)
            if result.modified_count == 1:
                written += 1
            else:
                print(f"    WARNING: matched={result.matched_count}, modified={result.modified_count}")
        except PyMongoError as exc:
            errors += 1
            print(f"    ERROR: failed to update {slug}: {exc}", file=sys.stderr)

    print("=" * 80)
    print(f"Scanned : {scanned}")
    print(f"Changed : {changed}")
    print(f"Written : {written}")
    print(f"Errors  : {errors}")

    if not args.apply:
        print("DRY RUN only. Re-run with --apply to write updates.")

    return 1 if errors else 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("Interrupted by user.")
        raise SystemExit(130)
