"""Guarded package delete action for AdminLTE package management."""

from __future__ import annotations

from typing import Any

from bson import ObjectId
from fastapi import Depends, Form, HTTPException
from fastapi.responses import RedirectResponse

from app.core.auth import require_admin
from app.core.database import get_collection
from app.routes import admin_packages


def _package_id_values(package: dict[str, Any]) -> list[Any]:
    values: list[Any] = []
    package_id = package.get("_id")
    if package_id is not None:
        values.append(package_id)
        values.append(str(package_id))
    return values


def _booking_query(package: dict[str, Any]) -> dict[str, Any]:
    slug = package.get("slug")
    name = package.get("name")
    package_ids = _package_id_values(package)
    clauses: list[dict[str, Any]] = [
        {"package_slug": slug},
        {"package.slug": slug},
        {"item_slug": slug},
        {"items.package_slug": slug},
        {"items.slug": slug},
        {"source.package_slug": slug},
        {"booking_type": "package", "package_name": name},
    ]
    if package_ids:
        clauses.extend([
            {"package_id": {"$in": package_ids}},
            {"package.id": {"$in": package_ids}},
            {"items.package_id": {"$in": package_ids}},
            {"source.package_id": {"$in": package_ids}},
        ])
    return {"$or": clauses}


def _payment_query(package: dict[str, Any], bookings: list[dict[str, Any]]) -> dict[str, Any]:
    slug = package.get("slug")
    package_ids = _package_id_values(package)
    booking_codes = [booking.get("booking_code") for booking in bookings if booking.get("booking_code")]
    booking_ids: list[Any] = []
    for booking in bookings:
        booking_id = booking.get("_id")
        if booking_id is not None:
            booking_ids.extend([booking_id, str(booking_id)])

    clauses: list[dict[str, Any]] = [
        {"package_slug": slug},
        {"metadata.package_slug": slug},
        {"source.package_slug": slug},
        {"item_details.id": slug},
    ]
    if package_ids:
        clauses.extend([
            {"package_id": {"$in": package_ids}},
            {"metadata.package_id": {"$in": package_ids}},
            {"source.package_id": {"$in": package_ids}},
        ])
    if booking_codes:
        clauses.extend([
            {"booking_code": {"$in": booking_codes}},
            {"source.booking_code": {"$in": booking_codes}},
        ])
    if booking_ids:
        clauses.extend([
            {"booking_id": {"$in": booking_ids}},
            {"source.id": {"$in": booking_ids}},
        ])
    return {"$or": clauses}


async def _package_delete_guard(package: dict[str, Any]) -> dict[str, Any]:
    bookings = await get_collection("bookings").find(_booking_query(package), {"_id": 1, "booking_code": 1}).to_list(length=500)
    booking_count = len(bookings)
    if booking_count > 0:
        return {
            "allowed": False,
            "reason": "has_bookings",
            "booking_count": booking_count,
            "payment_count": 0,
            "message": "Cannot delete package because this package has booking history.",
        }

    payment_count = await get_collection("payments").count_documents(_payment_query(package, bookings))
    if payment_count > 0:
        return {
            "allowed": False,
            "reason": "has_payments",
            "booking_count": 0,
            "payment_count": payment_count,
            "message": "Cannot delete package because this package has payment history.",
        }

    return {
        "allowed": True,
        "reason": "safe",
        "booking_count": 0,
        "payment_count": 0,
        "message": "Package can be deleted.",
    }


@admin_packages.router.post("/admin/packages/{slug}/delete", summary="Admin: Delete package when safe")
async def delete_package_when_safe(
    slug: str,
    confirm_delete: str | None = Form(None),
    admin: dict = Depends(require_admin),
):
    collection = get_collection("packages")
    package = await collection.find_one({"slug": slug})
    if not package:
        return RedirectResponse(url="/admin/packages?delete_error=not_found", status_code=303)

    if str(confirm_delete or "").lower() not in {"1", "true", "yes", "on"}:
        raise HTTPException(status_code=400, detail="Delete confirmation is required.")

    guard = await _package_delete_guard(package)
    if not guard["allowed"]:
        return RedirectResponse(
            url=(
                f"/admin/packages?delete_error={guard['reason']}"
                f"&booking_count={guard.get('booking_count', 0)}"
                f"&payment_count={guard.get('payment_count', 0)}"
            ),
            status_code=303,
        )

    await collection.delete_one({"_id": package["_id"]})
    return RedirectResponse(url="/admin/packages?deleted=1", status_code=303)
