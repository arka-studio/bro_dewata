from __future__ import annotations

from urllib.parse import urlencode

from fastapi import Depends, Form
from fastapi.responses import RedirectResponse

from app.core.auth import require_admin
from app.core.database import get_collection
from app.routes import admin_products

router = admin_products.router


def _redirect(url: str) -> RedirectResponse:
    return RedirectResponse(url=url, status_code=303)


def _vendor_url(vendor_slug: str | None, **params) -> str:
    slug = vendor_slug or ""
    clean_params = {key: value for key, value in params.items() if value not in (None, "")}
    suffix = f"?{urlencode(clean_params)}" if clean_params else ""
    if slug:
        return f"/admin/vendors/{slug}{suffix}"
    return f"/admin/products{suffix}"


def _product_reference_query(product: dict) -> dict:
    slug = product.get("slug")
    object_id = str(product.get("_id")) if product.get("_id") else None
    name = product.get("name")
    values = [value for value in [slug, object_id, name] if value]

    terms: list[dict] = []
    for value in values:
        terms.extend([
            {"product_slug": value},
            {"vendor_product_slug": value},
            {"selected_product.slug": value},
            {"product.slug": value},
            {"source.id": value},
            {"source.slug": value},
            {"items.slug": value},
            {"items.product_slug": value},
            {"items.product.slug": value},
            {"selected_products.slug": value},
            {"selected_products.product_slug": value},
            {"metadata.product_slug": value},
        ])
    if not terms:
        return {"_id": None}
    return {"$or": terms}


async def _related_counts(product: dict) -> tuple[int, int]:
    query = _product_reference_query(product)
    bookings = await get_collection("bookings").count_documents(query)
    payments = await get_collection("payments").count_documents(query)
    return bookings, payments


@router.post("/admin/products/{slug}/delete")
async def delete_vendor_product(slug: str, confirm_delete: str = Form(""), admin: dict = Depends(require_admin)):
    product = await get_collection("products").find_one({"slug": slug})
    if not product:
        return _redirect(_vendor_url(None, product_delete_error="not_found", product=slug))

    vendor_slug = product.get("vendor_slug")
    if confirm_delete != "true":
        return _redirect(_vendor_url(vendor_slug, product_delete_error="not_confirmed", product=slug))

    booking_count, payment_count = await _related_counts(product)
    if booking_count > 0:
        return _redirect(_vendor_url(
            vendor_slug,
            product_delete_error="has_bookings",
            product=slug,
            booking_count=booking_count,
            payment_count=payment_count,
        ))
    if payment_count > 0:
        return _redirect(_vendor_url(
            vendor_slug,
            product_delete_error="has_payments",
            product=slug,
            booking_count=booking_count,
            payment_count=payment_count,
        ))

    await get_collection("products").delete_one({"_id": product["_id"]})
    return _redirect(_vendor_url(vendor_slug, product_deleted="1", product=slug))
