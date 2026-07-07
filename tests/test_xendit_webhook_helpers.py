from app.services.xendit_time import parse_xendit_datetime
from app.services.xendit_webhook_helpers import effective_status, map_webhook_status, webhook_event_name
from app.services.xendit_webhook_identity import payment_identifiers, webhook_fingerprint
from app.services.xendit_webhook_update import build_status_values


def sample_capture_payload():
    return {
        "event": "payment.capture",
        "created": "2026-07-07T10:00:00Z",
        "data": {
            "payment_id": "py-test-001",
            "payment_request_id": "pr-test-001",
            "reference_id": "BD-PAY-20260707-0003",
            "status": "SUCCEEDED",
            "request_amount": 250000,
            "currency": "IDR",
            "captures": [{"capture_id": "cap-test-001"}],
        },
    }


def test_capture_payload_identifiers_and_status():
    payload = sample_capture_payload()
    identifiers = payment_identifiers(payload)

    assert webhook_event_name(payload) == "payment.capture"
    assert identifiers["payment_id"] == "py-test-001"
    assert identifiers["payment_request_id"] == "pr-test-001"
    assert identifiers["reference_id"] == "BD-PAY-20260707-0003"
    assert map_webhook_status("payment.capture", payload["data"]) == "paid"


def test_webhook_fingerprint_is_stable_for_retries():
    first = sample_capture_payload()
    second = sample_capture_payload()
    second["created"] = "2026-07-07T10:05:00Z"

    assert webhook_fingerprint(b"first", first) == webhook_fingerprint(b"second", second)


def test_paid_status_cannot_be_downgraded_by_expiry():
    assert effective_status("paid", "expired") == "paid"
    assert effective_status("pending", "paid") == "paid"


def test_capture_amount_and_currency_must_match():
    payment = {
        "status": "pending",
        "payable_amount": 250000,
        "gross_amount": 250000,
        "currency": "IDR",
        "xendit": {},
    }
    payload = sample_capture_payload()
    _, status, paid_at = build_status_values(payment, payload, "payment.capture")
    assert status == "paid"
    assert paid_at is not None

    payload["data"]["request_amount"] = 1000
    values, status, paid_at = build_status_values(payment, payload, "payment.capture")
    assert status == "payment_review"
    assert paid_at is None
    assert values["xendit.capture_verified"] is False


def test_parse_xendit_datetime_normalizes_utc():
    parsed = parse_xendit_datetime("2026-07-07T10:00:00Z")
    assert parsed is not None
    assert parsed.isoformat() == "2026-07-07T10:00:00+00:00"
