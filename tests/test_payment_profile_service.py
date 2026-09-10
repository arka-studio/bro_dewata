from app.services.payment_profile_service import (
    INTERNATIONAL_PROFILE,
    LOCAL_PROFILE,
    classify_payment_profile,
    normalize_whatsapp,
    payment_profile_for_booking,
    whatsapp_country_code,
)


def test_indonesia_plus_62_is_local():
    result = classify_payment_profile("Indonesia", "+62 812-3456-7890")
    assert result["profile"] == LOCAL_PROFILE
    assert result["country"] == "ID"
    assert result["whatsapp_country_code"] == "62"


def test_indonesia_foreign_whatsapp_is_international():
    assert classify_payment_profile("Indonesia", "+61 412345678")["profile"] == INTERNATIONAL_PROFILE
    assert classify_payment_profile("Indonesia", "+63 9171234567")["profile"] == INTERNATIONAL_PROFILE


def test_foreign_country_plus_62_is_international():
    result = classify_payment_profile("Australia", "+62 812345678")
    assert result["profile"] == INTERNATIONAL_PROFILE


def test_normalizes_common_whatsapp_formats():
    assert normalize_whatsapp("+62 812-3456-7890") == "6281234567890"
    assert normalize_whatsapp("0062 812 3456 7890") == "6281234567890"
    assert normalize_whatsapp("0812 3456 7890") == "6281234567890"
    assert whatsapp_country_code("+62 812345678") == "62"
    assert whatsapp_country_code("+61 412345678") == "61"


def test_stored_booking_profile_is_authoritative():
    booking = {
        "payment_profile": "international",
        "payment_profile_source": "country_and_whatsapp",
        "payment_country": "AU",
        "whatsapp_country_code": "61",
        "customer": {"country": "Indonesia", "whatsapp": "+62 812345678"},
    }
    result = payment_profile_for_booking(booking)
    assert result["profile"] == INTERNATIONAL_PROFILE
    assert result["country"] == "AU"
    assert result["whatsapp_country_code"] == "61"
