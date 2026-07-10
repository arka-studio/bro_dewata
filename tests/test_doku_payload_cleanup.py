from app.services.doku.clients import _remove_empty_optional_values


def test_empty_optional_values_are_removed_without_dropping_valid_falsey_values():
    payload = {
        "email": "",
        "phone": None,
        "reusableStatus": False,
        "amount": 0,
        "nested": {
            "paymentRequestId": "",
            "currency": "IDR",
        },
        "items": ["", None, {"name": "", "quantity": 1}],
    }

    assert _remove_empty_optional_values(payload) == {
        "reusableStatus": False,
        "amount": 0,
        "nested": {"currency": "IDR"},
        "items": [{"quantity": 1}],
    }
