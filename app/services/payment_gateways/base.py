from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from bson import ObjectId


@dataclass(slots=True)
class PaymentGatewayContext:
    module: str
    booking_id: str | ObjectId
    booking_code: str
    customer: dict[str, Any]
    gross_amount: int | float
    item_details: list[dict[str, Any]] = field(default_factory=list)
    booking_collection: str = "bookings"
    payment_mode: str = "full_payment"
    metadata: dict[str, Any] = field(default_factory=dict)
    selected_payment_method: str | None = None
    method_config: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class PaymentGatewayResult:
    gateway: str
    payment: dict[str, Any]
    gateway_reference: str | None = None
    gateway_status: str = "pending"
    checkout_action: dict[str, Any] = field(default_factory=dict)
    provider_payload: dict[str, Any] = field(default_factory=dict)


class PaymentGatewayAdapter:
    gateway_name = "base"

    async def create_payment(self, context: PaymentGatewayContext) -> PaymentGatewayResult:
        raise NotImplementedError

    async def sync_payment(self, payment: dict[str, Any]) -> dict[str, Any] | None:
        raise NotImplementedError

    def map_status(self, payload: dict[str, Any]) -> str:
        raise NotImplementedError
