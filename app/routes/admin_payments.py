from __future__ import annotations

from datetime import datetime, timezone
import json
import re
from decimal import Decimal
from typing import Any

from bson import ObjectId
from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app.core.auth import require_admin
from app.core.database import get_collection
from app.services.midtrans_service import midtrans_service
from app.services.payment_service import update_payment_from_midtrans_payload

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")

PAYMENT_STATUSES = [
    "pending",
    "paid",
    "payment_review",
    "expired",
    "cancelled",
    "failed",
    "refunded",
    "partial_refund",
    "gateway_not_configured",
]


def _json_safe(value: Any) -> Any:
    if isinstance(value, ObjectId):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, list):
        return [_json_safe(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    return value


def _doc_id_query(value: str) -> dict:
    value = str(value or "").strip()
    if ObjectId.is_valid(value):
        return {"_id": ObjectId(value)}
    return {
        "$or": [
            {"payment_code": value},
            {"midtrans.order_id": value},
        ]
    }


def _status_badge(status: str) -> str:
    return {
        "pending": "warning",
        "paid": "success",
        "payment_review": "info",
        "expired": "secondary",
        "cancelled": "secondary",
        "failed": "danger",
        "refunded": "info",
        "partial_refund": "info",
        "gateway_not_configured": "dark",
    }.get(str(status or ""), "secondary")


def _clean(value: Any) -> str | None:
    if value is None:
        return None
    value = str(value).strip()
    return value or None


def _amount(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0


def _customer_name(customer: dict[str, Any]) -> str:
    return str(
        customer.get("full_name")
        or customer.get("name")
        or customer.get("first_name")
        or "Guest"
    )


def _customer_phone(customer: dict[str, Any]) -> str | None:
    return _clean(customer.get("phone") or customer.get("whatsapp"))


def _prepare_payment(doc: dict) -> dict:
    item = _json_safe(doc)
    midtrans = item.get("midtrans") or {}
    source = item.get("source") or {}
    customer = item.get("customer") or {}
    status = str(item.get("status") or midtrans.get("transaction_status") or "pending")
    booking_code = item.get("booking_code") or source.get("booking_code")
    booking_id = source.get("id")
    collection = source.get("collection") or source.get("type") or "booking"
    source_module = source.get("module") or source.get("type") or source.get("collection") or "booking"

    item.update(
        {
            "status": status,
            "status_badge": _status_badge(status),
            "payment_code": item.get("payment_code") or str(item.get("_id")),
            "order_id": midtrans.get("order_id") or item.get("order_id"),
            "transaction_id": midtrans.get("transaction_id"),
            "transaction_status": midtrans.get("transaction_status"),
            "fraud_status": midtrans.get("fraud_status"),
            "payment_type": midtrans.get("payment_type") or item.get("selected_payment_method") or "-",
            "selected_payment_method": item.get("selected_payment_method") or midtrans.get("selected_payment_method"),
            "redirect_url": midtrans.get("redirect_url"),
            "snap_token": midtrans.get("snap_token"),
            "gross_amount": _amount(item.get("gross_amount") or item.get("amount")),
            "currency": item.get("currency") or "IDR",
            "customer_name": item.get("customer_name") or _customer_name(customer),
            "customer_phone": item.get("customer_whatsapp") or _customer_phone(customer),
            "customer_email": item.get("customer_email") or customer.get("email"),
            "source_collection": collection,
            "source_module": source_module,
            "booking_code": booking_code,
            "booking_id": booking_id,
            "booking_url": f"/admin/bookings/{booking_code or booking_id}" if (booking_code or booking_id) else None,
            "admin_notes": item.get("admin_notes"),
            "midtrans_json": json.dumps(midtrans, ensure_ascii=False, indent=2, default=str),
            "raw_json": json.dumps(item, ensure_ascii=False, indent=2, default=str),
        }
    )
    return item


def _payment_context(request: Request, admin: dict | None = None, **extra) -> dict:
    return {
        "request": request,
        "admin": admin or getattr(request.state, "admin", {"name": "Admin"}),
        "payment_statuses": PAYMENT_STATUSES,
        **extra,
    }


def _payment_query(q: str, status: str, source: str, method: str) -> dict:
    query: dict[str, Any] = {}
    ands: list[dict] = []

    if status != "all":
        query["status"] = status

    if source != "all":
        ands.append({"$or": [{"source.collection": source}, {"source.module": source}, {"source.type": source}]})

    if method != "all":
        ands.append({"$or": [{"selected_payment_method": method}, {"midtrans.payment_type": method}]})

    if q.strip():
        rx = {"$regex": re.escape(q.strip()), "$options": "i"}
        ands.append(
            {
                "$or": [
                    {"payment_code": rx},
                    {"midtrans.order_id": rx},
                    {"midtrans.transaction_id": rx},
                    {"source.booking_code": rx},
                    {"customer.full_name": rx},
                    {"customer.name": rx},
                    {"customer.phone": rx},
                    {"customer.whatsapp": rx},
                    {"customer.email": rx},
                ]
            }
        )

    if ands:
        query["$and"] = ands
    return query


async def _payment_methods() -> list[str]:
    methods = set()
    docs = await get_collection("payments").find(
        {},
        {"selected_payment_method": 1, "midtrans.payment_type": 1},
    ).to_list(length=1000)
    for doc in docs:
        if doc.get("selected_payment_method"):
            methods.add(str(doc["selected_payment_method"]))
        payment_type = ((doc.get("midtrans") or {}).get("payment_type"))
        if payment_type:
            methods.add(str(payment_type))
    return sorted(methods)


@router.get("/admin/payments", response_class=HTMLResponse)
async def payments_list(
    request: Request,
    q: str = Query(""),
    status: str = Query("all"),
    source: str = Query("all"),
    method: str = Query("all"),
    admin: dict = Depends(require_admin),
):
    collection = get_collection("payments")
    query = _payment_query(q, status, source, method)
    docs = await collection.find(query).sort("created_at", -1).to_list(length=500)
    payments = [_prepare_payment(doc) for doc in docs]
    stats = {
        "total": await collection.count_documents({}),
        "pending": await collection.count_documents({"status": "pending"}),
        "paid": await collection.count_documents({"status": "paid"}),
        "failed": await collection.count_documents({"status": {"$in": ["failed", "expired", "cancelled"]}}),
    }
    return templates.TemplateResponse(
        "admin/payments/list.html",
        _payment_context(
            request,
            admin,
            title="Payment Monitor — Bro Dewata Admin",
            payments=payments,
            stats=stats,
            methods=await _payment_methods(),
            current_q=q,
            current_status=status,
            current_source=source,
            current_method=method,
        ),
    )


@router.get("/admin/payments/{payment_id}", response_class=HTMLResponse)
async def payment_detail(request: Request, payment_id: str, admin: dict = Depends(require_admin)):
    payment_doc = await get_collection("payments").find_one(_doc_id_query(payment_id))
    if not payment_doc:
        raise HTTPException(status_code=404, detail="Payment not found")
    payment = _prepare_payment(payment_doc)
    booking = None
    if payment.get("booking_id") and ObjectId.is_valid(str(payment["booking_id"])):
        booking = await get_collection("bookings").find_one({"_id": ObjectId(str(payment["booking_id"]))})
    if not booking and payment.get("booking_code"):
        booking = await get_collection("bookings").find_one({"booking_code": payment["booking_code"]})
    return templates.TemplateResponse(
        "admin/payments/detail.html",
        _payment_context(
            request,
            admin,
            title=f"{payment['payment_code']} — Payment Monitor",
            payment=payment,
            booking=_json_safe(booking) if booking else None,
            midtrans_configured=midtrans_service.configured,
        ),
    )


@router.post("/admin/payments/{payment_id}/notes", response_class=HTMLResponse)
async def payment_notes_update(
    payment_id: str,
    admin_notes: str | None = Form(None),
    admin: dict = Depends(require_admin),
):
    collection = get_collection("payments")
    payment_doc = await collection.find_one(_doc_id_query(payment_id))
    if not payment_doc:
        raise HTTPException(status_code=404, detail="Payment not found")
    await collection.update_one(
        {"_id": payment_doc["_id"]},
        {"$set": {"admin_notes": _clean(admin_notes), "updated_at": datetime.now(timezone.utc)}},
    )
    return RedirectResponse(url=f"/admin/payments/{payment_doc.get('payment_code') or payment_id}?notes_updated=1", status_code=303)


@router.post("/admin/payments/{payment_id}/sync", response_class=HTMLResponse)
async def payment_midtrans_sync(payment_id: str, admin: dict = Depends(require_admin)):
    payment_doc = await get_collection("payments").find_one(_doc_id_query(payment_id))
    if not payment_doc:
        raise HTTPException(status_code=404, detail="Payment not found")

    midtrans = payment_doc.get("midtrans") or {}
    order_id = str(midtrans.get("order_id") or payment_doc.get("order_id") or "").strip()
    if not order_id:
        raise HTTPException(status_code=422, detail="Payment has no Midtrans order_id")
    if not midtrans_service.configured:
        raise HTTPException(status_code=503, detail="MIDTRANS_SERVER_KEY is not configured")

    payload = await midtrans_service.get_transaction_status(order_id)
    updated = await update_payment_from_midtrans_payload(payload, verified=True)
    code = (updated or payment_doc).get("payment_code") or payment_id
    return RedirectResponse(url=f"/admin/payments/{code}?synced=1", status_code=303)
