from datetime import datetime, timedelta, timezone

from app.routes.admin_bookings import _prepare_booking


def _paid_transport_booking(pickup_at: datetime) -> dict:
    return {
        "service_type": "airport_transfer",
        "status": "no_driver_available",
        "payment_status": "paid",
        "schedule": {"pickup_datetime": pickup_at},
    }


def test_search_driver_again_is_hidden_after_pickup_time():
    booking = _paid_transport_booking(datetime.now(timezone.utc) - timedelta(minutes=1))

    assert _prepare_booking(booking)["can_search_driver_again"] is False


def test_search_driver_again_remains_available_before_pickup_time():
    booking = _paid_transport_booking(datetime.now(timezone.utc) + timedelta(hours=1))

    assert _prepare_booking(booking)["can_search_driver_again"] is True
