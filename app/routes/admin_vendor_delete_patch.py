"""Guarded vendor delete action for AdminLTE vendor management.

This module mutates the existing vendors router so the delete endpoint is
registered before main.py includes vendors.router with prefix /admin/vendors.
"""

from __future__ import annotations

from typing import Any

from bson import ObjectId
from fastapi import Depends, Form, HTTPException
from fastapi.responses import RedirectResponse

from app.core.auth import require_admin
from app.core.database import get_collection
from app.routes import vendors


def _vendor_id_values(vendor: dict[str, Any]) -> list[Any]:
    values: list[Any] = []
    vendor_id = vendor.get("_id")
    if vendor_id is not None:
        values.append(vendor_id)
        values.append(str(vendor_id))
    return values


def _product_query(vendor: dict[str, Any]) -> dict[str, Any]:
    slug = vendor.get("slug")
    vendor_ids = _vendor_id_values(vendor)
    clauses: list[dict[str, Any]] = [{"vendor_slug": slug}, {"vendor.slug": slug}]
    if vendor_ids:
        clauses.extend([
            {"vendor_id": {"$in": vendor_ids}},
            {"vendor.id": {"$in": vendor_ids}},
        ])
    return {"$or": clauses}


def _booking_query(vendor: dict[str, Any], products: list[dict[str, Any]]) -> dict[str, Any]:
    slug = vendor.get("slug")
    vendor_ids = _vendor_id_values(vendor)
    product_slugs = [p.get("slug") for p in products if p.get("slug")]
    product_ids: list[Any] = []
    for product in products:
        pid = product.get("_id")
        if pid is not None:
            product_ids.extend([pid, str(pid)])

    clauses: list[dict[str, Any]] = [
        {"vendor_slug": slug},
        {"vendor.slug": slug},
        {"vendor_name": vendor.get("name")},
    ]
    if vendor_ids:
        clauses.extend([
            {"vendor_id": {"$in": vendor_ids}},
            {"vendor.id": {"$in": vendor_ids}},
        ])
    if product_slugs:
        clauses.extend([
            {"product_slug": {"$in": product_slugs}},
            {"items.product_slug": {"$in": product_slugs}},
            {"products.slug": {"$in": product_slugs}},
        ])
    if product_ids:
        clauses.extend([
            {"product_id": {"$in": product_ids}},
            {"items.product_id": {"$in": product_ids}},
            {"products.id": {"$in": product_ids}},
        ])
    return {"$or": clauses}


def _payment_query(
    vendor: dict[str, Any],
    products: list[dict[str, Any]],
    bookings: list[dict[str, Any]],
) -> dict[str, Any]:
    slug = vendor.get("slug")
    vendor_ids = _vendor_id_values(vendor)
    product_slugs = [p.get("slug") for p in products if p.get("slug")]
    booking_codes = [b.get("booking_code") for b in bookings if b.get("booking_code")]
    booking_ids: list[Any] = []
    for booking in bookings:
        bid = booking.get("_id")
        if bid is not None:
            booking_ids.extend([bid, str(bid)])

    clauses: list[dict[str, Any]] = [
        {"vendor_slug": slug},
        {"metadata.vendor_slug": slug},
        {"source.vendor_slug": slug},
    ]
    if vendor_ids:
        clauses.extend([
            {"vendor_id": {"$in": vendor_ids}},
            {"metadata.vendor_id": {"$in": vendor_ids}},
            {"source.vendor_id": {"$in": vendor_ids}},
        ])
    if product_slugs:
        clauses.extend([
            {"product_slug": {"$in": product_slugs}},
            {"metadata.product_slug": {"$in": product_slugs}},
            {"item_details.id": {"$in": product_slugs}},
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


async def _vendor_delete_guard(vendor: dict[str, Any]) -> dict[str, Any]:
    products_col = get_collection("products")
    bookings_col = get_collection("bookings")
    payments_col = get_collection("payments")

    products = await products_col.find(_product_query(vendor), {"_id": 1, "slug": 1}).to_list(length=500)
    product_count = len(products)
    if product_count > 0:
        return {
            "allowed": False,
            "reason": "has_products",
            "product_count": product_count,
            "booking_count": 0,
            "payment_count": 0,
            "message": "Cannot delete vendor. Please remove vendor products first.",
        }

    bookings = await bookings_col.find(_booking_query(vendor, products), {"_id": 1, "booking_code": 1}).to_list(length=500)
    booking_count = len(bookings)
    if booking_count > 0:
        return {
            "allowed": False,
            "reason": "has_bookings",
            "product_count": product_count,
            "booking_count": booking_count,
            "payment_count": 0,
            "message": "Cannot delete vendor because this vendor has booking history.",
        }

    payment_count = await payments_col.count_documents(_payment_query(vendor, products, bookings))
    if payment_count > 0:
        return {
            "allowed": False,
            "reason": "has_payments",
            "product_count": product_count,
            "booking_count": booking_count,
            "payment_count": payment_count,
            "message": "Cannot delete vendor because this vendor has payment history.",
        }

    return {
        "allowed": True,
        "reason": "safe",
        "product_count": 0,
        "booking_count": 0,
        "payment_count": 0,
        "message": "Vendor can be deleted.",
    }


def _blocked_redirect(slug: str, guard: dict[str, Any]) -> RedirectResponse:
    return RedirectResponse(
        url=(
            f"/admin/vendors/{slug}?delete_error={guard['reason']}"
            f"&product_count={guard.get('product_count', 0)}"
            f"&booking_count={guard.get('booking_count', 0)}"
            f"&payment_count={guard.get('payment_count', 0)}"
        ),
        status_code=303,
    )


@vendors.router.post("/{slug}/delete", summary="Admin: Delete vendor when safe")
async def delete_vendor_when_safe(
    slug: str,
    confirm_delete: str | None = Form(None),
    admin: dict = Depends(require_admin),
):
    """Hard-delete a vendor only when no products, bookings, or payments depend on it."""
    collection = get_collection("vendors")
    vendor = await collection.find_one({"slug": slug})
    if not vendor:
        return RedirectResponse(url="/admin/vendors?delete_error=not_found", status_code=303)

    if str(confirm_delete or "").lower() not in {"1", "true", "yes", "on"}:
        raise HTTPException(status_code=400, detail="Delete confirmation is required.")

    guard = await _vendor_delete_guard(vendor)
    if not guard["allowed"]:
        return _blocked_redirect(slug, guard)

    await collection.delete_one({"_id": vendor["_id"]})
    return RedirectResponse(url="/admin/vendors?deleted=1", status_code=303)
