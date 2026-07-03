from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any

from bson import ObjectId
from firebase_admin import messaging

from app.core.config import settings
from app.core.database import get_collection
from app.services.firebase_user_auth_service import FirebaseUserAuthError, get_firebase_admin_app


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _string_data(payload: dict[str, Any]) -> dict[str, str]:
    return {str(key): "" if value is None else str(value) for key, value in payload.items()}


def _driver_tokens(driver: dict[str, Any]) -> list[str]:
    tokens: list[str] = []
    for item in driver.get("fcm_tokens") or []:
        token = str((item or {}).get("token") or "").strip()
        if token and token not in tokens:
            tokens.append(token)

    legacy_token = str(driver.get("fcm_token") or "").strip()
    if legacy_token and legacy_token not in tokens:
        tokens.append(legacy_token)

    return tokens


async def remove_driver_fcm_token(driver_id: ObjectId, token: str) -> None:
    await get_collection("driver_users").update_one(
        {"_id": driver_id},
        {
            "$pull": {"fcm_tokens": {"token": token}},
            "$set": {"updated_at": now_utc()},
        },
    )


async def send_driver_job_offer_notification(
    *,
    driver: dict[str, Any],
    booking: dict[str, Any],
    offer: dict[str, Any],
) -> dict[str, Any]:
    driver_id = driver.get("_id")
    tokens = _driver_tokens(driver)
    token_source = "driver"
    test_token = str(settings.DRIVER_TEST_FCM_TOKEN or "").strip()
    if not tokens and test_token:
        tokens = [test_token]
        token_source = "test_fallback"
    booking_code = str(offer.get("booking_code") or booking.get("booking_code") or booking.get("_id") or "-")

    if not tokens:
        print(
            f"[DriverNotification] NO FCM TOKEN driver_id={driver_id} name={driver.get('name') or '-'} booking={booking_code}",
            flush=True,
        )
        return {"ok": False, "reason": "no_fcm_tokens", "sent": 0, "failed": 0}

    try:
        firebase_app = get_firebase_admin_app()
    except FirebaseUserAuthError as exc:
        print(f"[DriverNotification] FCM NOT CONFIGURED booking={booking_code} reason={exc}", flush=True)
        return {"ok": False, "reason": "fcm_not_configured", "sent": 0, "failed": len(tokens)}

    data = _string_data(
        {
            "type": "job_offer",
            "booking_id": booking.get("_id"),
            "booking_code": booking_code,
            "service_type": offer.get("service_type") or booking.get("service_type") or booking.get("module"),
            "offer_id": offer.get("_id"),
            "expires_at": offer.get("expires_at").isoformat() if hasattr(offer.get("expires_at"), "isoformat") else offer.get("expires_at"),
        }
    )
    message = messaging.MulticastMessage(
        tokens=tokens,
        notification=messaging.Notification(
            title="Job Baru Bro Dewata",
            body=f"{data.get('service_type') or 'Booking'} untuk {booking_code}",
        ),
        data=data,
        android=messaging.AndroidConfig(
            priority="high",
            notification=messaging.AndroidNotification(
                channel_id="job_offers",
                sound="default",
                click_action="FLUTTER_NOTIFICATION_CLICK",
            ),
        ),
        apns=messaging.APNSConfig(
            payload=messaging.APNSPayload(
                aps=messaging.Aps(sound="default", content_available=True)
            )
        ),
    )

    def _send():
        if hasattr(messaging, "send_each_for_multicast"):
            return messaging.send_each_for_multicast(message, app=firebase_app)
        return messaging.send_multicast(message, app=firebase_app)

    try:
        response = await asyncio.to_thread(_send)
    except Exception as exc:
        print(f"[DriverNotification] FCM SEND ERROR booking={booking_code} driver_id={driver_id} error={exc}", flush=True)
        return {"ok": False, "reason": "send_error", "sent": 0, "failed": len(tokens)}

    invalid_tokens: list[str] = []
    for token, item in zip(tokens, response.responses):
        if item.success:
            continue
        error_text = str(item.exception or "")
        if "registration-token-not-registered" in error_text or "Requested entity was not found" in error_text:
            invalid_tokens.append(token)

    if invalid_tokens and isinstance(driver_id, ObjectId):
        for token in invalid_tokens:
            await remove_driver_fcm_token(driver_id, token)

    print(
        "[DriverNotification] FCM JOB OFFER "
        f"booking={booking_code} driver_id={driver_id} "
        f"name={driver.get('name') or '-'} token_source={token_source} sent={response.success_count} failed={response.failure_count}",
        flush=True,
    )
    return {
        "ok": response.success_count > 0,
        "sent": response.success_count,
        "failed": response.failure_count,
        "invalid_tokens_removed": len(invalid_tokens),
    }
