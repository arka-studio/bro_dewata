from __future__ import annotations

from bson import ObjectId

from app.core.database import get_collection
from app.routes import checkout_routes
from app.services.payment_gateways.xendit_adapter import XenditPaymentAdapter
from app.services.payment_flow_service import ADAPTERS
from app.services.payment_service import now_utc


ADAPTERS["xendit"] = XenditPaymentAdapter()


async def _find_gateway_reusable_payment(
    booking_oid: ObjectId,
    payment_method: str,
):
    return await get_collection("payments").find_one(
        {
            "source.collection": "bookings",
            "source.id": booking_oid,
            "selected_payment_method": payment_method,
            "status": {"$in": ["pending", "payment_review"]},
            "expires_at": {"$gt": now_utc()},
            "$or": [
                {"midtrans.snap_token": {"$exists": True, "$nin": [None, ""]}},
                {"xendit.payment_request_id": {"$exists": True, "$nin": [None, ""]}},
            ],
        },
        sort=[("created_at", -1)],
    )


checkout_routes._find_reusable_payment = _find_gateway_reusable_payment
