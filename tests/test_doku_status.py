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


def test_pending_payment_flag_reason_wins_over_paid_amount_schema():
    payload = {
        "virtualAccountData": {
            "paymentFlagReason": {"english": "Pending", "indonesia": "Belum Terbayar"},
            "paidAmount": {"value": "15000.00", "currency": "IDR"},
        }
    }
    assert map_doku_status(payload) == "pending"


def test_snap_payment_notification_without_timestamp_is_paid():
    payload = {
        "virtualAccountNo": "123456",
        "paymentRequestId": "PAYMENT-REQUEST-1",
        "paidAmount": {"value": "15000.00", "currency": "IDR"},
    }
    assert map_doku_status(payload) == "paid"
    assert payment_identifiers(payload)["virtual_account_no"] == "123456"


def test_explicit_provider_status_still_wins():
    assert map_doku_status({"virtualAccountData": {"paymentFlagStatus": "00"}}) == "paid"


def test_checkout_order_expired_overrides_pending_transaction_status():
    payload = {
        "order": {"invoice_number": "INV-123", "status": "ORDER_EXPIRED"},
        "transaction": {"status": "PENDING"},
    }
    assert map_doku_status(payload, current_status="pending", integration_mode="checkout") == "expired"


def test_checkout_order_expired_does_not_regress_paid_payment():
    payload = {
        "order": {"invoice_number": "INV-123", "status": "ORDER_EXPIRED"},
        "transaction": {"status": "PENDING"},
    }
    assert map_doku_status(payload, current_status="paid", integration_mode="checkout") == "paid"
