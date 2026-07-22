from __future__ import annotations

import json
import logging
import re
from typing import Any
from urllib.parse import quote

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse

from app.core.auth import require_admin
from app.core.config import settings

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/admin/destination-areas", tags=["Admin Destination Areas"])

DEFAULT_GEMINI_MODEL = "gemini-2.5-flash"
AI_TIMEOUT_SECONDS = 30.0
SHORT_DESCRIPTION_MAX = 180
SEO_TITLE_MAX = 65
SEO_DESCRIPTION_MAX = 165


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", str(value or "").strip().lower()).strip("-")
    return slug[:100]


def _normalize_aliases(value: Any) -> list[str]:
    raw_items = value if isinstance(value, list) else re.split(r"[\n,;]+", str(value or ""))
    aliases: list[str] = []
    seen: set[str] = set()
    for item in raw_items:
        alias = " ".join(str(item or "").strip().split())
        key = alias.casefold()
        if not alias or key in seen:
            continue
        seen.add(key)
        aliases.append(alias)
    return aliases[:40]


def _validate_generation_payload(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="A valid JSON request is required.")

    name = " ".join(str(payload.get("name") or "").strip().split())
    slug = _slugify(payload.get("slug") or name)
    aliases = _normalize_aliases(payload.get("aliases"))
    has_image = payload.get("has_image") is True

    missing: list[str] = []
    if not name:
        missing.append("area name")
    if not slug:
        missing.append("slug")
    if not aliases:
        missing.append("at least one address alias")
    if not has_image:
        missing.append("cover image")

    if missing:
        raise HTTPException(
            status_code=400,
            detail="Complete " + ", ".join(missing) + " before generating AI content.",
        )

    return {
        "name": name[:120],
        "slug": slug,
        "aliases": aliases,
    }


def _gemini_model_name() -> str:
    model = str(getattr(settings, "GEMINI_MODEL", "") or DEFAULT_GEMINI_MODEL).strip()
    if model.startswith("models/"):
        model = model.removeprefix("models/").strip()
    return model or DEFAULT_GEMINI_MODEL


def _gemini_generate_content_url(model: str) -> str:
    return f"https://generativelanguage.googleapis.com/v1beta/models/{quote(model, safe='')}:generateContent"


def _clean_plain_text(value: Any, max_length: int) -> str:
    text = str(value or "").strip()
    text = re.sub(r"^```(?:json|text)?\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*```$", "", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = text.replace("**", "").replace("__", "")
    text = " ".join(text.split())
    if len(text) <= max_length:
        return text

    clipped = text[: max_length + 1]
    if " " in clipped:
        clipped = clipped.rsplit(" ", 1)[0]
    return clipped.rstrip(" ,;:-")


def _parse_generated_payload(result: Any) -> dict[str, str]:
    try:
        parts = result.get("candidates", [{}])[0].get("content", {}).get("parts", [])
        raw_text = "".join(str(part.get("text") or "") for part in parts).strip()
    except (AttributeError, IndexError, TypeError) as exc:
        raise ValueError("Gemini returned an invalid response structure.") from exc

    if not raw_text:
        raise ValueError("Gemini returned an empty response.")

    raw_text = re.sub(r"^```(?:json)?\s*", "", raw_text, flags=re.IGNORECASE)
    raw_text = re.sub(r"\s*```$", "", raw_text)
    data = json.loads(raw_text)
    if not isinstance(data, dict):
        raise ValueError("Gemini did not return a JSON object.")

    generated = {
        "short_description": _clean_plain_text(data.get("short_description"), SHORT_DESCRIPTION_MAX),
        "seo_title": _clean_plain_text(data.get("seo_title"), SEO_TITLE_MAX),
        "seo_description": _clean_plain_text(data.get("seo_description"), SEO_DESCRIPTION_MAX),
    }
    if not all(generated.values()):
        raise ValueError("Gemini returned incomplete area metadata.")
    return generated


def _generation_prompt(area: dict[str, Any]) -> str:
    aliases = ", ".join(area["aliases"])
    return f"""
You are writing concise English copy for Bro Dewata, a Bali travel platform.
Create metadata for a curated Bali destination area page using only the admin-approved facts below.

Approved facts:
- Area name: {area['name']}
- URL slug: {area['slug']}
- Location aliases: {aliases}

Return ONLY valid JSON with exactly these string fields:
{{
  "short_description": "...",
  "seo_title": "...",
  "seo_description": "..."
}}

Rules:
- English only, with no HTML or Markdown.
- short_description: one natural sentence, 100-180 characters, suitable for an area card.
- seo_title: clear search title, maximum 60 characters where practical, area name near the beginning, and "Bro Dewata" at the end.
- seo_description: 140-160 characters where practical and accurately describes exploring the area.
- Do not invent destination counts, ratings, reviews, prices, opening hours, distances, travel times, historical claims, or specific attractions.
- Do not use unsupported superlatives such as best, top, number one, most popular, or must-visit.
- Do not add facts that cannot be inferred safely from the approved area name and aliases.
""".strip()


@router.post("/generate-content", response_class=JSONResponse)
async def generate_destination_area_content(
    request: Request,
    admin: dict = Depends(require_admin),
):
    del admin
    try:
        payload = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail="A valid JSON request is required.") from exc

    area = _validate_generation_payload(payload)
    api_key = str(
        getattr(settings, "GEMINI_API_KEY", "")
        or getattr(settings, "GENAI_API_KEY", "")
        or ""
    ).strip()
    if not api_key:
        raise HTTPException(status_code=503, detail="Gemini API key is not configured.")

    model = _gemini_model_name()
    try:
        async with httpx.AsyncClient(timeout=AI_TIMEOUT_SECONDS) as client:
            response = await client.post(
                _gemini_generate_content_url(model),
                headers={
                    "Content-Type": "application/json",
                    "x-goog-api-key": api_key,
                },
                json={
                    "contents": [
                        {
                            "role": "user",
                            "parts": [{"text": _generation_prompt(area)}],
                        }
                    ],
                    "generationConfig": {
                        "responseMimeType": "application/json",
                        "temperature": 0.35,
                    },
                },
            )
            if response.status_code >= 400:
                logger.warning(
                    "Destination area AI generation failed area=%s status=%s model=%s body=%s",
                    area["slug"],
                    response.status_code,
                    model,
                    response.text[:500],
                )
                raise HTTPException(
                    status_code=502,
                    detail=f"AI generation failed with status {response.status_code}.",
                )
            generated = _parse_generated_payload(response.json())
    except HTTPException:
        raise
    except (httpx.TimeoutException, httpx.NetworkError):
        logger.exception("Destination area AI request failed area=%s model=%s", area["slug"], model)
        raise HTTPException(status_code=504, detail="AI generation timed out or could not be reached.")
    except Exception:
        logger.exception("Unable to generate destination area metadata area=%s model=%s", area["slug"], model)
        raise HTTPException(status_code=502, detail="AI returned invalid destination area metadata.")

    response = JSONResponse({"ok": True, "model": model, **generated})
    response.headers["Cache-Control"] = "no-store, max-age=0"
    return response
