"""Import property_type.txt into the MongoDB master_categories collection.

Usage:
    python -m scripts.import_property_types

Environment:
    MONGO_URI      - MongoDB connection string
    MONGO_DB_NAME  - MongoDB database name
    GEMINI_API_KEY or GENAI_API_KEY - Gemini API key for description generation
    GEMINI_MODEL   - optional Gemini model name (default: gemini-2.5-flash)
"""

import asyncio
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path
import sys

# Ensure project root is importable (so `from app...` works when running the script)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from motor.motor_asyncio import AsyncIOMotorClient
from app.core.config import settings

DEFAULT_MODEL = "gemini-2.5-flash"
GEMINI_MODEL = os.getenv("GEMINI_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL
def _read_dotenv_var(varname: str) -> str:
    env_path = Path(__file__).resolve().parent.parent / ".env"
    if not env_path.exists():
        return ""
    try:
        for line in env_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if "=" not in line:
                continue
            k, v = line.split("=", 1)
            if k.strip() != varname:
                continue
            v = v.strip().strip('"').strip("'")
            return v
    except Exception:
        return ""

GEMINI_API_KEY = (
    os.getenv("GEMINI_API_KEY")
    or os.getenv("GENAI_API_KEY")
    or _read_dotenv_var("GEMINI_API_KEY")
    or _read_dotenv_var("GENAI_API_KEY")
    or ""
).strip()

SOURCE_FILE = Path(__file__).resolve().parent.parent / "docs" / "property_type.txt"
COLLECTION_NAME = "master_categories"


def _format_label(raw: str) -> str:
    clean = re.sub(r"[\*_]+", "", raw).strip()
    clean = re.sub(r"[_\-]+", " ", clean)
    return clean.title()


def _format_id(raw: str) -> str:
    clean = re.sub(r"\*.*$", "", raw).strip()
    clean = clean.replace(" ", "-").replace("_", "-")
    clean = re.sub(r"-+", "-", clean)
    return clean.lower()


def _build_description_prompt(label: str) -> str:
    return (
        "Write a short English description for a travel category. "
        "Keep it concise, useful for tourists, and no more than 120 characters. "
        f"Category: {label}."
    )


def call_gemini(prompt: str, retries: int = 3) -> str:
    if not GEMINI_API_KEY:
        return ""

    model = urllib.parse.quote(GEMINI_MODEL, safe="")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={GEMINI_API_KEY}"
    payload = {
        "contents": [
            {
                "role": "user",
                "parts": [{"text": prompt}],
            }
        ],
        "generationConfig": {
            "temperature": 0.3,
            "responseMimeType": "text/plain",
        },
    }
    body = json.dumps(payload).encode("utf-8")

    for attempt in range(1, retries + 1):
        request = urllib.request.Request(
            url,
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )

        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                result = json.loads(response.read().decode("utf-8"))
                parts = (
                    result.get("candidates", [{}])[0]
                    .get("content", {})
                    .get("parts", [])
                )
                text = "".join(part.get("text", "") for part in parts)
                return text.strip()
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", errors="ignore")
            print(f"[Gemini] HTTP error attempt {attempt}: {error.code} {detail[:250]}")
        except Exception as error:
            print(f"[Gemini] error attempt {attempt}: {error}")

        time.sleep(2 * attempt)

    return ""


def generate_description(label: str) -> str:
    description = call_gemini(_build_description_prompt(label))
    if description:
        return description
    return f"{label} service for travelers and visitors."


def read_property_types() -> list[tuple[str, str]]:
    if not SOURCE_FILE.exists():
        raise FileNotFoundError(f"Source file not found: {SOURCE_FILE}")

    items = []
    with SOURCE_FILE.open("r", encoding="utf-8") as handle:
        for raw_line in handle:
            line = raw_line.strip()
            if not line:
                continue
            line = line.split("*")[0].strip()
            if not line:
                continue
            item_id = _format_id(line)
            label = _format_label(line)
            items.append((item_id, label))

    return items


async def import_property_types() -> None:
    client = AsyncIOMotorClient(settings.MONGO_URI, serverSelectionTimeoutMS=10_000)
    db = client[settings.MONGO_DB_NAME]
    col = db[COLLECTION_NAME]

    try:
        await client.admin.command("ping")
    except Exception as exc:
        print(f"[ERROR] MongoDB connection failed: {exc}")
        client.close()
        return

    print(f"Connected to MongoDB: {settings.MONGO_DB_NAME}")
    items = read_property_types()
    inserted = 0
    updated = 0

    for item_id, label in items:
        existing = await col.find_one({"id": item_id})
        if existing:
            if existing.get("description"):
                print(f"[SKIP] {item_id} already exists with description")
                continue
            description = generate_description(label)
            if description:
                await col.update_one(
                    {"id": item_id},
                    {"$set": {"description": description}},
                )
                updated += 1
                print(f"[UPDATE] {item_id} added missing description")
            else:
                print(f"[WARN] {item_id} existing doc has no description and Gemini did not return one")
            continue

        description = generate_description(label)
        doc = {
            "id": item_id,
            "label": label,
            "description": description,
            "is_active": True,
        }
        await col.insert_one(doc)
        inserted += 1
        print(f"[INSERT] {item_id}")

    client.close()
    print(f"\nDone. inserted={inserted}, updated={updated}")


if __name__ == "__main__":
    asyncio.run(import_property_types())
