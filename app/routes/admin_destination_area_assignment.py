from __future__ import annotations

import re
import unicodedata
from datetime import datetime, timezone
from typing import Any

from bson import ObjectId
from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app.core.auth import require_admin
from app.core.database import get_collection
from app.routes.admin_destination_areas import _find_area, _serialize_area

router = APIRouter(prefix="/admin/destination-areas", tags=["Admin Destination Area Assignment"])
templates = Jinja2Templates(directory="app/templates")

MAX_PREVIEW_PROPERTIES = 5000
BROAD_ALIAS_MARKERS = ("kabupaten ", " regency")
EXACT_LOCATION_FIELDS = (
    ("alamat.kecamatan", ("alamat", "kecamatan")),
    ("alamat.kelurahan", ("alamat", "kelurahan")),
    ("alamat.desa", ("alamat", "desa")),
)
ADDRESS_FIELDS = (
    ("alamat.alamat_lengkap", ("alamat", "alamat_lengkap")),
    ("formatted_address", ("formatted_address",)),
    ("address", ("address",)),
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _normalize_text(value: Any) -> str:
    text = unicodedata.normalize("NFKC", str(value or "")).casefold()
    text = re.sub(r"[^\w]+", " ", text, flags=re.UNICODE)
    return " ".join(text.split())


def _nested_value(doc: dict[str, Any], path: tuple[str, ...]) -> Any:
    value: Any = doc
    for key in path:
        if not isinstance(value, dict):
            return None
        value = value.get(key)
    return value


def _is_broad_alias(alias: str) -> bool:
    normalized = _normalize_text(alias)
    if len(normalized) < 3:
        return True
    padded = f" {normalized} "
    return any(marker.strip() in normalized for marker in BROAD_ALIAS_MARKERS) or padded in {
        " bali ",
        " indonesia ",
    }


def _usable_aliases(area: dict[str, Any]) -> list[str]:
    aliases: list[str] = []
    seen: set[str] = set()
    for value in area.get("aliases") or []:
        alias = " ".join(str(value or "").strip().split())
        normalized = _normalize_text(alias)
        if not normalized or normalized in seen or _is_broad_alias(alias):
            continue
        seen.add(normalized)
        aliases.append(alias)
    return aliases


def _match_alias_in_property(prop: dict[str, Any], aliases: list[str]) -> dict[str, str] | None:
    normalized_aliases = [(alias, _normalize_text(alias)) for alias in aliases]

    for field_name, path in EXACT_LOCATION_FIELDS:
        field_value = str(_nested_value(prop, path) or "").strip()
        normalized_field = _normalize_text(field_value)
        if not normalized_field:
            continue
        for alias, normalized_alias in normalized_aliases:
            if normalized_field == normalized_alias:
                return {
                    "alias": alias,
                    "field": field_name,
                    "value": field_value,
                    "match_type": "exact",
                }

    for field_name, path in ADDRESS_FIELDS:
        field_value = str(_nested_value(prop, path) or "").strip()
        normalized_field = _normalize_text(field_value)
        if not normalized_field:
            continue
        haystack = f" {normalized_field} "
        for alias, normalized_alias in normalized_aliases:
            if f" {normalized_alias} " in haystack:
                return {
                    "alias": alias,
                    "field": field_name,
                    "value": field_value,
                    "match_type": "whole_word",
                }

    return None


def _property_name(prop: dict[str, Any]) -> str:
    return str(
        prop.get("nama_tempat")
        or prop.get("name")
        or prop.get("title")
        or prop.get("slug")
        or "Untitled Destination"
    )


def _property_address(prop: dict[str, Any]) -> str:
    address = prop.get("alamat") or {}
    return str(
        address.get("alamat_lengkap")
        or prop.get("formatted_address")
        or prop.get("address")
        or ", ".join(
            str(part)
            for part in [address.get("desa"), address.get("kelurahan"), address.get("kecamatan"), address.get("kabupaten")]
            if part
        )
        or "-"
    )


def _area_alias_map(areas: list[dict[str, Any]]) -> dict[str, list[str]]:
    return {
        str(area.get("slug") or ""): _usable_aliases(area)
        for area in areas
        if area.get("slug") and not area.get("is_archived")
    }


def _matching_areas(prop: dict[str, Any], aliases_by_area: dict[str, list[str]]) -> dict[str, dict[str, str]]:
    matches: dict[str, dict[str, str]] = {}
    for slug, aliases in aliases_by_area.items():
        match = _match_alias_in_property(prop, aliases)
        if match:
            matches[slug] = match
    return matches


def _evaluate_property(
    prop: dict[str, Any],
    *,
    area_slug: str,
    aliases_by_area: dict[str, list[str]],
) -> dict[str, Any] | None:
    matches = _matching_areas(prop, aliases_by_area)
    current_match = matches.get(area_slug)
    current_area = str(prop.get("area_slug") or "").strip()
    assignment = prop.get("area_assignment") or {}
    locked = assignment.get("locked") is True

    if not current_match and current_area != area_slug:
        return None

    conflict_slugs = sorted(slug for slug in matches if slug != area_slug)
    if current_area == area_slug:
        status = "assigned"
        selectable = False
    elif locked:
        status = "locked"
        selectable = False
    elif current_area and current_area != area_slug:
        status = "assigned_other"
        selectable = False
    elif conflict_slugs:
        status = "conflict"
        selectable = False
    elif current_match:
        status = "safe"
        selectable = True
    else:
        return None

    match = current_match or {
        "alias": str(assignment.get("matched_alias") or "Manual assignment"),
        "field": str(assignment.get("matched_field") or "area_slug"),
        "value": _property_address(prop),
        "match_type": str(assignment.get("source") or "manual"),
    }

    return {
        "id": str(prop.get("_id") or ""),
        "name": _property_name(prop),
        "slug": str(prop.get("slug") or ""),
        "category": str(prop.get("tipe_produk") or "destination").replace("_", " ").replace("-", " ").title(),
        "address": _property_address(prop),
        "current_area": current_area,
        "status": status,
        "selectable": selectable,
        "matched_alias": match.get("alias") or "-",
        "matched_field": match.get("field") or "-",
        "matched_value": match.get("value") or "-",
        "match_type": match.get("match_type") or "-",
        "conflict_slugs": conflict_slugs,
        "locked": locked,
    }


async def _active_areas() -> list[dict[str, Any]]:
    return await get_collection("destination_areas").find(
        {"is_archived": {"$ne": True}},
        {"slug": 1, "name": 1, "aliases": 1, "is_archived": 1},
    ).to_list(length=1000)


async def _preview_rows(area: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, int], list[str]]:
    all_areas = await _active_areas()
    aliases_by_area = _area_alias_map(all_areas)
    area_slug = str(area.get("slug") or "")
    broad_aliases = [str(alias) for alias in area.get("aliases") or [] if _is_broad_alias(str(alias))]

    projection = {
        "nama_tempat": 1,
        "name": 1,
        "title": 1,
        "slug": 1,
        "tipe_produk": 1,
        "alamat": 1,
        "formatted_address": 1,
        "address": 1,
        "area_slug": 1,
        "area_assignment": 1,
        "is_published": 1,
        "hidden": 1,
    }
    docs = await get_collection("properties").find(
        {"is_published": {"$ne": False}, "hidden": {"$ne": True}},
        projection,
    ).limit(MAX_PREVIEW_PROPERTIES).to_list(length=MAX_PREVIEW_PROPERTIES)

    rows: list[dict[str, Any]] = []
    stats = {"safe": 0, "assigned": 0, "conflict": 0, "assigned_other": 0, "locked": 0}
    for prop in docs:
        row = _evaluate_property(prop, area_slug=area_slug, aliases_by_area=aliases_by_area)
        if not row:
            continue
        stats[row["status"]] = stats.get(row["status"], 0) + 1
        rows.append(row)

    status_order = {"safe": 0, "conflict": 1, "assigned_other": 2, "locked": 3, "assigned": 4}
    rows.sort(key=lambda item: (status_order.get(item["status"], 99), item["name"].casefold()))
    return rows, stats, broad_aliases


def _admin_identity(admin: dict[str, Any]) -> str:
    return str(admin.get("email") or admin.get("name") or admin.get("sub") or "admin")


@router.get("/{identifier}/properties", response_class=HTMLResponse)
async def destination_area_property_preview(
    identifier: str,
    request: Request,
    admin: dict = Depends(require_admin),
):
    area_doc = await _find_area(identifier)
    area = _serialize_area(area_doc)
    rows, stats, broad_aliases = await _preview_rows(area_doc)
    return templates.TemplateResponse(
        "admin/destination_areas/properties.html",
        {
            "request": request,
            "admin": admin,
            "title": f"{area['name']} Property Assignment — Bro Dewata Admin",
            "area": area,
            "rows": rows,
            "stats": stats,
            "broad_aliases": broad_aliases,
            "preview_limit": MAX_PREVIEW_PROPERTIES,
        },
    )


@router.post("/{identifier}/assign")
async def destination_area_assign_selected(
    identifier: str,
    property_ids: list[str] = Form(default=[]),
    admin: dict = Depends(require_admin),
):
    area = await _find_area(identifier)
    if area.get("is_archived") is True:
        raise HTTPException(status_code=409, detail="Restore this area before assigning properties.")

    object_ids = [ObjectId(value) for value in property_ids if ObjectId.is_valid(value)]
    if not object_ids:
        return RedirectResponse(
            url=f"/admin/destination-areas/{area['_id']}/properties?assigned=0&skipped=0",
            status_code=303,
        )

    aliases_by_area = _area_alias_map(await _active_areas())
    properties = await get_collection("properties").find(
        {"_id": {"$in": object_ids}},
        {
            "nama_tempat": 1,
            "name": 1,
            "title": 1,
            "slug": 1,
            "tipe_produk": 1,
            "alamat": 1,
            "formatted_address": 1,
            "address": 1,
            "area_slug": 1,
            "area_assignment": 1,
            "is_published": 1,
            "hidden": 1,
        },
    ).to_list(length=len(object_ids))

    assigned = 0
    skipped = 0
    area_slug = str(area.get("slug") or "")
    now = _utcnow()
    assigned_by = _admin_identity(admin)
    collection = get_collection("properties")

    for prop in properties:
        if prop.get("is_published") is False or prop.get("hidden") is True:
            skipped += 1
            continue
        evaluation = _evaluate_property(prop, area_slug=area_slug, aliases_by_area=aliases_by_area)
        if not evaluation or not evaluation.get("selectable"):
            skipped += 1
            continue

        result = await collection.update_one(
            {
                "_id": prop["_id"],
                "$or": [
                    {"area_assignment.locked": {"$ne": True}},
                    {"area_assignment": {"$exists": False}},
                ],
                "$or": [
                    {"area_slug": {"$in": [None, ""]}},
                    {"area_slug": {"$exists": False}},
                ],
            },
            {
                "$set": {
                    "area_slug": area_slug,
                    "area_assignment": {
                        "source": "alias",
                        "matched_alias": evaluation["matched_alias"],
                        "matched_field": evaluation["matched_field"],
                        "matched_value": evaluation["matched_value"],
                        "match_type": evaluation["match_type"],
                        "assigned_at": now,
                        "assigned_by": assigned_by,
                        "locked": False,
                        "needs_review": False,
                    },
                }
            },
        )
        if result.modified_count:
            assigned += 1
        else:
            skipped += 1

    missing_count = max(len(object_ids) - len(properties), 0)
    skipped += missing_count
    return RedirectResponse(
        url=f"/admin/destination-areas/{area['_id']}/properties?assigned={assigned}&skipped={skipped}",
        status_code=303,
    )
