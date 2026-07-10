from datetime import datetime, timezone

from app.routes.payment_routes import _json_safe


def test_nested_checkout_action_datetime_is_serialized():
    expires_at = datetime(2026, 7, 11, 4, 30, tzinfo=timezone.utc)
    payload = {
        "checkout_action": {
            "type": "present_to_customer",
            "presentation": "virtual_account",
            "expires_at": expires_at,
        }
    }

    result = _json_safe(payload)

    assert result["checkout_action"]["expires_at"] == "2026-07-11T04:30:00+00:00"
