from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timedelta, timezone
from html import unescape
from typing import Any
from urllib.parse import quote

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from pymongo import ReturnDocument

from app.core.config import settings
from app.core.database import get_collection

logger = logging.getLogger(__name__)

DEFAULT_GEMINI_MODEL = "gemini-2.5-flash"
LOCK_STALE_AFTER = timedelta(minutes=5)

FIELD_SHORT_DESCRIPTION = "short_description"
FIELD_CONTENT = "konten_halaman_website"
FIELD_ROUTE = "jalur_wisata"
FIELD_HIGHLIGHTS = "highlights"
FIELD_FAQS = "faqs"
FIELD_META_TITLE = "meta_data.title"
FIELD_META_DESCRIPTION = "meta_data.description"

ENRICHMENT_FIELDS = (
    FIELD_SHORT_DESCRIPTION,
    FIELD_CONTENT,
    FIELD_ROUTE,
    FIELD_HIGHLIGHTS,
    FIELD_FAQS,
    FIELD_META_TITLE,
    FIELD_META_DESCRIPTION,
)


class FAQItem(BaseModel):
    model_config = ConfigDict(extra="ignore")

    question: str = Field(min_length=5, max_length=220)
    answer: str = Field(min_length=10, max_length=1800)


class MetaDataResult(BaseModel):
    model_config = ConfigDict(extra="ignore")

    title: str | None = None
    description: str | None = None


class PropertyEnrichmentResult(BaseModel):
    model_config = ConfigDict(extra="ignore")

    short_description: str | None = None
    konten_halaman_website: str | None = None
    jalur_wisata: str | None = None
    highlights: list[str] | None = None
    faqs: list[FAQItem] | None = None
    meta_data: MetaDataResult | None = None


def _clean_text(value: Any) -> str:
    return " ".join(str(value or "").split()).strip()


def _has_value(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, tuple, set, dict)):
        return bool(value)
    return True


def get_missing_enrichment_fields(doc: dict[str, Any]) -> list[str]:
    meta = doc.get("meta_data") if isinstance(doc.get("meta_data"), dict) else {}
    checks = {
        FIELD_SHORT_DESCRIPTION: doc.get("short_description"),
        FIELD_CONTENT: doc.get("konten_halaman_website"),
        FIELD_ROUTE: doc.get("jalur_wisata"),
        FIELD_HIGHLIGHTS: doc.get("highlights"),
        FIELD_FAQS: doc.get("faqs") or doc.get("faq"),
        FIELD_META_TITLE: meta.get("title"),
        FIELD_META_DESCRIPTION: meta.get("description"),
    }
    return [field for field in ENRICHMENT_FIELDS if not _has_value(checks[field])]


def enrichment_status_values(doc: dict[str, Any]) -> dict[str, str]:
    meta = doc.get("meta_data") if isinstance(doc.get("meta_data"), dict) else {}
    content_complete = all(
        _has_value(value)
        for value in (
            doc.get("short_description"),
            doc.get("konten_halaman_website"),
            doc.get("highlights"),
        )
    )
    faq_complete = _has_value(doc.get("faqs") or doc.get("faq"))
    route_complete = _has_value(doc.get("jalur_wisata"))
    meta_complete = _has_value(meta.get("title")) and _has_value(meta.get("description"))
    missing = get_missing_enrichment_fields(doc)
    return {
        "enrichment.text_status": "completed" if not missing else "pending",
        "enrichment.content_status": "completed" if content_complete else "pending",
        "enrichment.faq_status": "completed" if faq_complete else "pending",
        "enrichment.meta_status": "completed" if meta_complete else "pending",
        "enrichment.route_status": "completed" if route_complete else "pending",
    }


def _gemini_model_name() -> str:
    model = (getattr(settings, "GEMINI_MODEL", "") or DEFAULT_GEMINI_MODEL).strip()
    if model.startswith("models/"):
        model = model.removeprefix("models/").strip()
    return model or DEFAULT_GEMINI_MODEL


def _gemini_generate_content_url(model: str) -> str:
    return f"https://generativelanguage.googleapis.com/v1beta/models/{quote(model, safe='')}:generateContent"


def _strip_tags(value: str) -> str:
    text = re.sub(r"<[^>]+>", " ", value or "")
    return _clean_text(unescape(text))


def _truncate_at_word(value: str, limit: int) -> str:
    value = _clean_text(value)
    if len(value) <= limit:
        return value
    shortened = value[: limit + 1].rsplit(" ", 1)[0].rstrip(" ,;:-")
    return shortened or value[:limit].rstrip()


def _normalize_plain_text(value: Any, *, minimum: int, maximum: int, field: str) -> str:
    text = _strip_tags(str(value or ""))
    if len(text) < minimum:
        raise ValueError(f"Gemini returned {field} that is too short.")
    return _truncate_at_word(text, maximum)


def _normalize_html(value: Any, *, minimum_text: int, field: str) -> str:
    html = str(value or "").strip()
    html = re.sub(r"^```(?:html|json)?", "", html, flags=re.IGNORECASE).strip()
    html = re.sub(r"```$", "", html).strip()
    html = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", html)
    if re.search(r"<(script|iframe|object|embed|style)\b", html, flags=re.IGNORECASE):
        raise ValueError(f"Gemini returned unsafe HTML for {field}.")
    if re.search(r"\son\w+\s*=", html, flags=re.IGNORECASE):
        raise ValueError(f"Gemini returned unsafe attributes for {field}.")
    text = _strip_tags(html)
    if len(text) < minimum_text:
        raise ValueError(f"Gemini returned {field} that is too short.")
    return html


def _normalize_highlights(value: Any) -> list[str]:
    if not isinstance(value, list):
        raise ValueError("Gemini highlights must be an array.")
    highlights: list[str] = []
    for item in value:
        text = _truncate_at_word(_strip_tags(str(item or "")), 180)
        if text and text not in highlights:
            highlights.append(text)
    if len(highlights) < 3:
        raise ValueError("Gemini must return at least three highlights.")
    return highlights[:6]


def _normalize_faqs(value: Any) -> list[dict[str, str]]:
    try:
        parsed = [FAQItem.model_validate(item) for item in (value or [])]
    except ValidationError as exc:
        raise ValueError("Gemini returned invalid FAQ data.") from exc
    if len(parsed) < 3:
        raise ValueError("Gemini must return at least three FAQs.")
    return [
        {
            "question": _truncate_at_word(_strip_tags(item.question), 220),
            "answer": _truncate_at_word(_strip_tags(item.answer), 1200),
        }
        for item in parsed[:5]
    ]


def _field_instructions(field: str) -> str:
    instructions = {
        FIELD_SHORT_DESCRIPTION: (
            '"short_description": a concise 1-2 sentence summary in English, 100-240 characters.'
        ),
        FIELD_CONTENT: (
            '"konten_halaman_website": 3-4 useful English paragraphs as HTML. '
            "Use only <p>, <strong>, <br>, <ul>, and <li>."
        ),
        FIELD_ROUTE: (
            '"jalur_wisata": a practical suggested visit flow in English as HTML. '
            "Use only <strong> and <br>; do not invent travel times."
        ),
        FIELD_HIGHLIGHTS: (
            '"highlights": an array of 3-6 concise, non-duplicative English highlights.'
        ),
        FIELD_FAQS: (
            '"faqs": an array of 3-5 objects with plain-text "question" and "answer".'
        ),
        FIELD_META_TITLE: (
            '"meta_data.title": an English SEO title around 45-65 characters. '
            "Keep the destination name prominent and avoid keyword stuffing."
        ),
        FIELD_META_DESCRIPTION: (
            '"meta_data.description": an English SEO description around 130-160 characters.'
        ),
    }
    return instructions[field]


def _build_prompt(doc: dict[str, Any], missing_fields: list[str]) -> str:
    address = doc.get("alamat") if isinstance(doc.get("alamat"), dict) else {}
    source = doc.get("source") if isinstance(doc.get("source"), dict) else {}
    name = doc.get("nama_tempat") or doc.get("name") or doc.get("slug") or "Bali destination"
    category = doc.get("tipe_produk") or doc.get("category_id") or source.get("primary_type") or "destination"
    factual_input = {
        "name": name,
        "category": category,
        "address": address,
        "rating": source.get("rating") or doc.get("rating"),
        "user_ratings_total": source.get("user_ratings_total") or doc.get("user_ratings_total"),
        "google_types": source.get("types") or [],
        "business_status": source.get("business_status"),
        "existing_short_description": doc.get("short_description") or "",
        "existing_content": doc.get("konten_halaman_website") or "",
        "existing_route": doc.get("jalur_wisata") or "",
        "existing_highlights": doc.get("highlights") or [],
        "existing_faqs": doc.get("faqs") or doc.get("faq") or [],
        "existing_meta_data": doc.get("meta_data") or {},
    }
    requested = "\n".join(f"- {_field_instructions(field)}" for field in missing_fields)
    return f"""
You are creating accurate destination content for Bro Dewata, a Bali travel platform.

Generate ONLY the missing fields listed below. Do not rewrite, repeat, or return fields that are not requested.
Return one valid JSON object with the exact nested field names requested.
Write all generated content in English, except proper nouns and local place names.

Requested fields:
{requested}

Factual safety rules:
- Use only facts supported by the input.
- Do not invent entrance fees, opening hours, dress codes, historical dates, construction dates, travel times, official policies, accessibility, facilities, or religious requirements.
- Do not claim a place is ancient, centuries old, sacred, guarded, free, always open, or officially maintained unless the input explicitly states it.
- When operational information is unavailable, omit it instead of guessing.
- Avoid unsupported superlatives such as "the best", "must-visit", or "world-famous".
- Do not mention that content was generated by AI.

Input data:
{json.dumps(factual_input, ensure_ascii=False, default=str)}

Return JSON only.
""".strip()


def _extract_response_text(result: dict[str, Any]) -> str:
    candidates = result.get("candidates") or []
    if not candidates:
        raise ValueError("Gemini returned no candidates.")
    parts = ((candidates[0] or {}).get("content") or {}).get("parts") or []
    text = "".join(str((part or {}).get("text") or "") for part in parts).strip()
    if not text:
        raise ValueError("Gemini returned an empty response.")
    text = re.sub(r"^```(?:json)?", "", text, flags=re.IGNORECASE).strip()
    text = re.sub(r"```$", "", text).strip()
    return text


def _validated_updates(raw_data: dict[str, Any], requested_fields: list[str]) -> dict[str, Any]:
    try:
        result = PropertyEnrichmentResult.model_validate(raw_data)
    except ValidationError as exc:
        raise ValueError("Gemini returned an invalid enrichment structure.") from exc

    updates: dict[str, Any] = {}
    meta = result.meta_data

    for field in requested_fields:
        if field == FIELD_SHORT_DESCRIPTION:
            updates[field] = _normalize_plain_text(
                result.short_description,
                minimum=60,
                maximum=260,
                field=field,
            )
        elif field == FIELD_CONTENT:
            updates[field] = _normalize_html(
                result.konten_halaman_website,
                minimum_text=250,
                field=field,
            )
        elif field == FIELD_ROUTE:
            updates[field] = _normalize_html(
                result.jalur_wisata,
                minimum_text=100,
                field=field,
            )
        elif field == FIELD_HIGHLIGHTS:
            updates[field] = _normalize_highlights(result.highlights)
        elif field == FIELD_FAQS:
            updates[field] = _normalize_faqs(result.faqs)
        elif field == FIELD_META_TITLE:
            updates[field] = _normalize_plain_text(
                meta.title if meta else None,
                minimum=20,
                maximum=70,
                field=field,
            )
        elif field == FIELD_META_DESCRIPTION:
            updates[field] = _normalize_plain_text(
                meta.description if meta else None,
                minimum=80,
                maximum=165,
                field=field,
            )

    return updates


async def _call_gemini(doc: dict[str, Any], missing_fields: list[str]) -> tuple[dict[str, Any], str]:
    api_key = (getattr(settings, "GEMINI_API_KEY", "") or getattr(settings, "GENAI_API_KEY", "") or "").strip()
    if not api_key:
        raise RuntimeError("Gemini API key is not configured.")

    model = _gemini_model_name()
    prompt = _build_prompt(doc, missing_fields)
    async with httpx.AsyncClient(timeout=45.0) as client:
        response = await client.post(
            _gemini_generate_content_url(model),
            headers={
                "Content-Type": "application/json",
                "x-goog-api-key": api_key,
            },
            json={
                "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": {
                    "responseMimeType": "application/json",
                    "temperature": 0.3,
                },
            },
        )
    if response.status_code >= 400:
        logger.warning(
            "Gemini destination enrichment failed slug=%s status=%s model=%s body=%s",
            doc.get("slug"),
            response.status_code,
            model,
            response.text[:500],
        )
        raise RuntimeError(f"Gemini enrichment failed with status {response.status_code}.")

    response_data = response.json()
    raw_data = json.loads(_extract_response_text(response_data))
    if not isinstance(raw_data, dict):
        raise ValueError("Gemini response must be a JSON object.")
    return _validated_updates(raw_data, missing_fields), model


async def sync_enrichment_status(slug: str) -> dict[str, Any] | None:
    collection = get_collection("properties")
    doc = await collection.find_one({"slug": slug})
    if not doc:
        return None
    status_values = enrichment_status_values(doc)
    await collection.update_one(
        {"_id": doc["_id"]},
        {"$set": {**status_values, "updated_at": datetime.now(timezone.utc)}},
    )
    doc.update({key.split(".")[-1]: value for key, value in status_values.items()})
    return doc


async def enrich_missing_property_fields(slug: str) -> dict[str, Any]:
    collection = get_collection("properties")
    initial_doc = await collection.find_one({"slug": slug})
    if not initial_doc:
        return {"status": "not_found", "slug": slug}

    initial_missing = get_missing_enrichment_fields(initial_doc)
    if not initial_missing:
        now = datetime.now(timezone.utc)
        await collection.update_one(
            {"_id": initial_doc["_id"]},
            {
                "$set": {
                    **enrichment_status_values(initial_doc),
                    "enrichment.completed_at": now,
                    "enrichment.last_error": None,
                    "updated_at": now,
                }
            },
        )
        return {"status": "completed", "slug": slug, "generated_fields": [], "missing_fields": []}

    now = datetime.now(timezone.utc)
    stale_before = now - LOCK_STALE_AFTER
    claimed = await collection.find_one_and_update(
        {
            "slug": slug,
            "$or": [
                {"enrichment.text_status": {"$ne": "processing"}},
                {"enrichment.started_at": {"$lt": stale_before}},
                {"enrichment.started_at": {"$exists": False}},
            ],
        },
        {
            "$set": {
                "enrichment.text_status": "processing",
                "enrichment.started_at": now,
                "enrichment.last_error": None,
                "updated_at": now,
            },
            "$inc": {"enrichment.attempt_count": 1},
        },
        return_document=ReturnDocument.AFTER,
    )
    if not claimed:
        current = await collection.find_one({"slug": slug}, {"enrichment": 1}) or {}
        return {
            "status": ((current.get("enrichment") or {}).get("text_status") or "processing"),
            "slug": slug,
            "missing_fields": initial_missing,
        }

    missing_fields = get_missing_enrichment_fields(claimed)
    if not missing_fields:
        await sync_enrichment_status(slug)
        return {"status": "completed", "slug": slug, "generated_fields": [], "missing_fields": []}

    try:
        generated_updates, model = await _call_gemini(claimed, missing_fields)

        latest_doc = await collection.find_one({"slug": slug})
        if not latest_doc:
            return {"status": "not_found", "slug": slug}
        still_missing = set(get_missing_enrichment_fields(latest_doc))
        safe_updates = {
            field: value
            for field, value in generated_updates.items()
            if field in still_missing
        }

        set_values: dict[str, Any] = dict(safe_updates)
        finished_at = datetime.now(timezone.utc)
        projected_doc = dict(latest_doc)
        projected_meta = dict(projected_doc.get("meta_data") or {})
        for field, value in safe_updates.items():
            if field == FIELD_META_TITLE:
                projected_meta["title"] = value
            elif field == FIELD_META_DESCRIPTION:
                projected_meta["description"] = value
            else:
                projected_doc[field] = value
        projected_doc["meta_data"] = projected_meta
        remaining = get_missing_enrichment_fields(projected_doc)

        set_values.update(enrichment_status_values(projected_doc))
        set_values.update(
            {
                "content_language": "en",
                "enrichment.generated_by": model,
                "enrichment.generated_at": finished_at,
                "enrichment.completed_at": finished_at if not remaining else None,
                "enrichment.last_error": None,
                "updated_at": finished_at,
            }
        )
        await collection.update_one({"_id": latest_doc["_id"]}, {"$set": set_values})

        return {
            "status": "completed" if not remaining else "partial",
            "slug": slug,
            "generated_fields": sorted(safe_updates.keys()),
            "missing_fields": remaining,
        }
    except Exception as exc:
        failed_at = datetime.now(timezone.utc)
        logger.exception("Destination enrichment failed slug=%s", slug)
        latest_doc = await collection.find_one({"slug": slug}) or claimed
        status_values = enrichment_status_values(latest_doc)
        status_values["enrichment.text_status"] = "failed"
        await collection.update_one(
            {"slug": slug},
            {
                "$set": {
                    **status_values,
                    "enrichment.last_error": str(exc)[:1000],
                    "enrichment.failed_at": failed_at,
                    "updated_at": failed_at,
                }
            },
        )
        return {
            "status": "failed",
            "slug": slug,
            "missing_fields": get_missing_enrichment_fields(latest_doc),
            "message": "Destination details could not be generated yet.",
        }


async def get_property_enrichment_status(slug: str) -> dict[str, Any]:
    doc = await get_collection("properties").find_one({"slug": slug})
    if not doc:
        return {"status": "not_found", "slug": slug}
    missing = get_missing_enrichment_fields(doc)
    enrichment = doc.get("enrichment") if isinstance(doc.get("enrichment"), dict) else {}
    raw_status = enrichment.get("text_status")
    if not missing:
        status = "completed"
    elif raw_status == "processing":
        status = "processing"
    elif raw_status == "failed":
        status = "failed"
    else:
        status = "pending"
    return {
        "status": status,
        "slug": slug,
        "missing_fields": missing,
        "last_error": enrichment.get("last_error") if status == "failed" else None,
    }
