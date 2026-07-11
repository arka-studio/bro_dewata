from decimal import Decimal

from app.services.doku.status import map_doku_status, payment_identifiers, webhook_amount


def test_checkout_failed_remains_pending_for_retry():
    assert map_doku_status(
        {"transaction": {"status": "FAILED"}},
        current_status="pending",
        integration_mode="checkout",
    ) == "pending"


def test_paid_is_irreversible_except_refund():
    assert map_doku_status({"transaction": {"status": "PENDING"}}, current_status="paid") == "paid"
    assert map_doku_status({"transaction": {"status": "REFUNDED"}}, current_status="paid") == "refunded"


def test_va_paid_amount_without_payment_identity_remains_pending():
    payload = {
        "virtualAccountData": {
            "virtualAccountNo": "123456",
            "paidAmount": {"value": "15000.00", "currency": "IDR"},
        }
    }
    assert map_doku_status(payload) == "pending"
    assert webhook_amount(payload) == Decimal("15000.00")


def test_snap_payment_notification_with_explicit_payment_evidence_is_paid():
    payload = {
        "virtualAccountData": {
            "virtualAccountNo": "123456",
            "paymentRequestId": "PAYMENT-REQUEST-1",
            "paidAmount": {"value": "15000.00", "currency": "IDR"},
            "trxDateTime": "2026-07-11T10:00:00+07:00",
        }
    }
    assert map_doku_status(payload) == "paid"
    assert payment_identifiers(payload)["virtual_account_no"] == "123456"


def test_explicit_provider_status_still_wins():
    assert map_doku_status({"virtualAccountData": {"paymentFlagStatus": "00"}}) == "paid"
