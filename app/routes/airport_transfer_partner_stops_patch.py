from __future__ import annotations

import logging
import re
from inspect import signature
from typing import Any

from app.services.airport_transfer_partner_stops import (
    find_partner_stops_for_route,
    merge_partner_and_google_stops,
)
from app.services.airport_transfer_partner_takeover import (
    find_takeover_partner_for_route,
)
from app.services.airport_transfer_search import AirportTransferSearchService
from app.services.airport_transfer_pricing import AirportTransferPricingService
from app.services.google_maps_cache import GoogleMapsCacheService
from app.services.airport_transfer_partner_reroute import choose_auto_partner_reroute

logger = logging.getLogger(__name__)

PARTNER_DESTINATION_CATEGORY_BY_STOP_CATEGORY = {
    "restaurant": "restaurant",
    "coffee_shop": "cafe",
    "convenience_store": "convenience-store",
    "pharmacy": "pharmacy",
    "atm": "atm",
    "mini_market": "mini-market",
}
_SAFE_SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def _build_partner_detail_url(category: str, slug: str) -> str | None:
    """Build an internal partner URL without accepting arbitrary redirects."""
    destination_category = PARTNER_DESTINATION_CATEGORY_BY_STOP_CATEGORY.get(
        str(category or "").strip().lower()
    )
    normalized_slug = str(slug or "").strip().lower()
    if not destination_category or not _SAFE_SLUG_RE.fullmatch(normalized_slug):
        return None
    return f"/destinations/{destination_category}/{normalized_slug}"


def _attach_partner_detail_urls(partner_stops: list[dict[str, Any]], category: str) -> None:
    for partner in partner_stops:
        if not isinstance(partner, dict) or partner.get("is_partner") is not True:
            continue
        partner_url = _build_partner_detail_url(
            category,
            str(partner.get("partner_slug") or ""),
        )
        if partner_url:
            partner["partner_url"] = partner_url


def _preserve_partner_stops_in_existing_filters() -> None:
    """Keep partner cards eligible if another existing stop filter runs later."""
    try:
        from app.services import airport_transfer_stop_state_patch as stop_state_patch
    except Exception:
        return

    current = getattr(stop_state_patch, "_place_allowed", None)
    if not callable(current) or getattr(current, "_brodewata_partner_passthrough", False):
        return

    original = current

    def place_allowed_with_partner_passthrough(place, category, keep_place_ids):
        if isinstance(place, dict) and place.get("is_partner") is True:
            return True
        return original(place, category, keep_place_ids)

    setattr(place_allowed_with_partner_passthrough, "_brodewata_partner_passthrough", True)
    stop_state_patch._place_allowed = place_allowed_with_partner_passthrough


async def _apply_auto_reroute(
    result: dict[str, Any],
    partner: dict[str, Any],
    route_doc: dict[str, Any],
) -> None:
    route = result.setdefault("route", {})
    for key in (
        "route_hash",
        "distance_meters",
        "distance_text",
        "duration_seconds",
        "duration_text",
        "encoded_polyline",
        "legs",
        "pickup",
        "destination",
    ):
        if key in route_doc:
            route[key] = route_doc[key]

    tiers = await AirportTransferPricingService.get_active_tiers()
    tiers_by_id = {str(tier.get("id") or ""): tier for tier in tiers}
    has_restaurant_stop = str(partner.get("category") or "") == "restaurant"
    distance_meters = int(route.get("distance_meters") or 0)
    for option in result.get("vehicle_options") or []:
        tier = tiers_by_id.get(str(option.get("id") or ""))
        if not tier:
            continue
        breakdown = AirportTransferPricingService.calculate_price_breakdown(
            tier=tier,
            distance_meters=distance_meters,
            has_restaurant_stop=has_restaurant_stop,
        )
        option["price"] = breakdown["total"]
        option["currency"] = breakdown["currency"]
        option["price_breakdown"] = breakdown

    recommended = result.get("recommended_tier") or {}
    recommended_option = next(
        (
            option
            for option in result.get("vehicle_options") or []
            if str(option.get("id") or "") == str(recommended.get("id") or "")
        ),
        None,
    )
    if recommended_option:
        result["recommended_tier"] = recommended_option
        result["price_breakdown"] = recommended_option.get("price_breakdown") or {}

    result["auto_partner_reroute"] = partner
    result["auto_selected_stop_place_ids"] = [partner["place_id"]]


def _install_partner_stop_overlay() -> None:
    _preserve_partner_stops_in_existing_filters()

    current = AirportTransferSearchService.perform_search
    if getattr(current, "_brodewata_partner_stop_overlay", False):
        return

    original = current

    async def perform_search_with_partner_stops(*args: Any, **kwargs: Any) -> dict[str, Any]:
        try:
            arguments = signature(original).bind_partial(*args, **kwargs).arguments
        except TypeError:
            arguments = dict(kwargs)

        result = await original(*args, **kwargs)
        selected_stop_ids = list(arguments.get("selected_stop_place_ids") or [])
        reroute = None
        if not selected_stop_ids:
            try:
                reroute = await choose_auto_partner_reroute(
                    base_route=result.get("route") or {},
                    pickup_place_id=str(arguments.get("pickup_place_id") or ""),
                    pickup_name=str(arguments.get("pickup_name") or ""),
                    destination_place_id=str(arguments.get("destination_place_id") or ""),
                    destination_name=str(arguments.get("destination_name") or ""),
                    route_resolver=GoogleMapsCacheService.get_route,
                )
            except Exception:
                logger.exception("Airport transfer automatic partner reroute lookup failed; preserving the original route.")

        if reroute:
            partner, route_doc = reroute
            await _apply_auto_reroute(result, partner, route_doc)

        route = result.get("route") or {}
        encoded_polyline = str(route.get("encoded_polyline") or "").strip()
        optional_stops = result.get("optional_stops")
        if not encoded_polyline or not isinstance(optional_stops, dict):
            return result

        search_failures = result.get("search_failures")
        if not isinstance(search_failures, dict):
            search_failures = {}
            result["search_failures"] = search_failures

        for category, google_stops in list(optional_stops.items()):
            if not isinstance(google_stops, list):
                continue

            takeover_partner = None
            try:
                takeover_partner = await find_takeover_partner_for_route(
                    encoded_polyline=encoded_polyline,
                    category=str(category),
                )
            except Exception:
                # Tier 2 is additive. A failure here must not remove the existing
                # Tier 1 overlay or organic Google stop behavior.
                logger.exception(
                    "Airport transfer Tier 2 lookup failed for category=%s; falling back to Tier 1 and Google results.",
                    category,
                )

            if takeover_partner:
                _attach_partner_detail_urls([takeover_partner], str(category))
                optional_stops[category] = [takeover_partner]
                search_failures[category] = False
                continue

            try:
                partner_stops = await find_partner_stops_for_route(
                    encoded_polyline=encoded_polyline,
                    category=str(category),
                )
            except Exception:
                logger.exception(
                    "Airport transfer partner lookup failed for category=%s; preserving Google results.",
                    category,
                )
                continue

            if not partner_stops:
                continue

            _attach_partner_detail_urls(partner_stops, str(category))
            optional_stops[category] = merge_partner_and_google_stops(
                partner_stops,
                google_stops,
            )
            # A valid partner result is enough to render the category even when
            # the organic Google lookup failed. With no partner, the old failure
            # behavior remains untouched.
            search_failures[category] = False

        return result

    setattr(perform_search_with_partner_stops, "_brodewata_partner_stop_overlay", True)
    AirportTransferSearchService.perform_search = staticmethod(perform_search_with_partner_stops)


_install_partner_stop_overlay()
