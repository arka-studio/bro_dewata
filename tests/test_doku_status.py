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


def test_snap_payment_notification_is_paid():
    payload = {
        "virtualAccountData": {
            "virtualAccountNo": "123456",
            "paidAmount": {"value": "15000.00", "currency": "IDR"},
        }
    }
    assert map_doku_status(payload) == "paid"
    assert webhook_amount(payload) == Decimal("15000.00")
    assert payment_identifiers(payload)["virtual_account_no"] == "123456"
