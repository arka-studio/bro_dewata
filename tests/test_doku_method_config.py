from app.services.payment_method_config_service import DOKU_METHOD_DEFAULTS, default_payment_method_docs


def test_card_uses_checkout_and_other_methods_use_snap():
    assert DOKU_METHOD_DEFAULTS["credit_card"] == {
        "integration_mode": "checkout",
        "channel": "CREDIT_CARD",
    }
    assert DOKU_METHOD_DEFAULTS["qris"]["integration_mode"] == "snap_qris"
    assert DOKU_METHOD_DEFAULTS["bca_va"]["integration_mode"] == "snap_va"
    assert DOKU_METHOD_DEFAULTS["permata_va"] == {
        "integration_mode": "snap_va",
        "channel": "VIRTUAL_ACCOUNT_BANK_PERMATA",
    }


def test_new_default_methods_are_routed_to_doku():
    docs = {item["method_id"]: item for item in default_payment_method_docs()}
    assert all(item["gateway"] == "doku" for item in docs.values())
    assert docs["credit_card"]["doku"]["channel"] == "CREDIT_CARD"
