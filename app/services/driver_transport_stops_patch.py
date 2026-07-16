from __future__ import annotations

from app.services.booking_service import BookingService
from app.services.transport_stops_service import enrich_transport_stops, route_summary_from_booking, stops_from_booking, route_points_from_booking


if not getattr(BookingService, "_transport_stops_driver_patch_applied", False):
    _original_driver_job_screen_payload = BookingService._driver_job_screen_payload
    _original_driver_job_payload = BookingService._driver_job_payload
    _original_dashboard_next_job_payload = BookingService._dashboard_next_job_payload

    def _driver_job_screen_payload_with_stops(job: dict) -> dict:
        payload = _original_driver_job_screen_payload(job)
        stops = stops_from_booking(job)
        if stops:
            payload["stops"] = stops
            payload["selected_stops"] = stops
            payload["route_points"] = route_points_from_booking(job)
            payload["route_summary"] = route_summary_from_booking(job)
            payload["has_stops"] = True
            payload["stop_count"] = len(stops)
        else:
            payload.setdefault("stops", [])
            payload.setdefault("route_points", route_points_from_booking(job))
            payload.setdefault("has_stops", False)
            payload.setdefault("stop_count", 0)
        return payload

    def _driver_job_payload_with_stops(job: dict) -> dict:
        payload = _original_driver_job_payload(job)
        # Pending job offers return a preview-only payload; enrich the preview without exposing full booking details.
        if payload.get("has_full_details") is False:
            preview = payload.get("job_preview") or {}
            stops = stops_from_booking(job)
            preview["stops"] = stops
            preview["route_points"] = route_points_from_booking(job)
            preview["route_summary"] = route_summary_from_booking(job)
            preview["has_stops"] = bool(stops)
            preview["stop_count"] = len(stops)
            payload["job_preview"] = preview
            return payload
        return enrich_transport_stops(payload, job)

    def _dashboard_next_job_payload_with_stops(job: dict) -> dict:
        payload = _original_dashboard_next_job_payload(job)
        stops = stops_from_booking(job)
        if stops:
            payload["stops"] = stops
            payload["route_points"] = route_points_from_booking(job)
            payload["route_summary"] = route_summary_from_booking(job)
            payload["has_stops"] = True
            payload["stop_count"] = len(stops)
        return payload

    BookingService._driver_job_screen_payload = staticmethod(_driver_job_screen_payload_with_stops)
    BookingService._driver_job_payload = staticmethod(_driver_job_payload_with_stops)
    BookingService._dashboard_next_job_payload = staticmethod(_dashboard_next_job_payload_with_stops)
    BookingService._transport_stops_driver_patch_applied = True
