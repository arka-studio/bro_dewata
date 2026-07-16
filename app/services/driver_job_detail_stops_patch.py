from __future__ import annotations

from app.services.booking_service import BookingService
from app.services.transport_stops_service import enrich_transport_stops


if not getattr(BookingService, "_transport_stops_job_detail_patch_applied", False):
    _original_get_job_detail = BookingService.get_job_detail

    async def get_job_detail_with_transport_stops(driver_id: str, booking_id: str) -> dict:
        payload = await _original_get_job_detail(driver_id, booking_id)
        if not isinstance(payload, dict):
            return payload
        # get_job_detail returns the serialized booking payload. Use it as both
        # payload and source so selected_stops/stops in the response are always
        # converted into canonical stops + route_points fields.
        return enrich_transport_stops(payload, payload)

    BookingService.get_job_detail = staticmethod(get_job_detail_with_transport_stops)
    BookingService._transport_stops_job_detail_patch_applied = True
