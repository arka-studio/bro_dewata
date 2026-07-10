from app.services.doku.va_payload import normalize_create_va_payload


def test_closed_amount_va_does_not_send_open_amount_limits():
    payload = {
        "virtualAccountTrxType": "C",
        "totalAmount": {"value": "100000.00", "currency": "IDR"},
        "additionalInfo": {
            "channel": "VIRTUAL_ACCOUNT_BCA",
            "virtualAccountConfig": {
                "reusableStatus": False,
                "minAmount": "100000.00",
                "maxAmount": "100000.00",
            },
        },
    }

    assert normalize_create_va_payload(payload) == {
        "virtualAccountTrxType": "C",
        "totalAmount": {"value": "100000.00", "currency": "IDR"},
        "additionalInfo": {"channel": "VIRTUAL_ACCOUNT_BCA"},
    }


def test_open_amount_va_keeps_limits():
    payload = {
        "virtualAccountTrxType": "O",
        "additionalInfo": {
            "channel": "VIRTUAL_ACCOUNT_BCA",
            "virtualAccountConfig": {
                "minAmount": "10000.00",
                "maxAmount": "5000000.00",
            },
        },
    }

    assert normalize_create_va_payload(payload)["additionalInfo"]["virtualAccountConfig"]["minAmount"] == "10000.00"
