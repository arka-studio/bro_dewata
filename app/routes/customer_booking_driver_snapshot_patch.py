from __future__ import annotations

from app.routes import customer_bookings_dashboard_patch as _dashboard


_ORIGINAL_BOOKING_DETAIL_BODY = _dashboard._booking_detail_body


def _booking_detail_body_with_driver_snapshot(booking: dict, latest_payment: dict | None = None) -> str:
    """Render assigned driver from dispatch snapshot when legacy fields are absent.

    Driver dispatch stores the assigned driver in booking.driver_snapshot. The
    customer booking detail page historically looked only at booking.driver or
    booking.assigned_driver, so accepted jobs could show Booking Accepted while
    still displaying "No driver assigned".
    """
    if isinstance(booking, dict):
        driver_snapshot = booking.get("driver_snapshot") or {}
        if driver_snapshot and not booking.get("driver") and not booking.get("assigned_driver"):
            booking = {
                **booking,
                "driver": driver_snapshot,
                "assigned_driver": driver_snapshot,
            }
    return _ORIGINAL_BOOKING_DETAIL_BODY(booking, latest_payment)


_dashboard._booking_detail_body = _booking_detail_body_with_driver_snapshot
