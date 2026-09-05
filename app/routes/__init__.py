# app/routes package

import importlib

from app.routes import customer_bookings_dashboard_patch  # noqa: F401
from app.routes import customer_booking_driver_snapshot_patch  # noqa: F401
from app.routes import driver_assignment_driver_snapshot_patch  # noqa: F401
from app.routes import driver_assignment_driver_type_patch  # noqa: F401
from app.routes import driver_offer_seen_patch  # noqa: F401
from app.services import driver_transport_stops_patch  # noqa: F401
from app.services import driver_job_detail_stops_patch  # noqa: F401
from app.routes import customer_rental_handover_patch  # noqa: F401
from app.routes import customer_bookings_nav_patch  # noqa: F401
from app.routes import airport_transfer_booking_routes  # noqa: F401
from app.routes import public_airport_transfer_destinations  # noqa: F401
from app.routes import airport_transfer_result_whatsapp_patch  # noqa: F401
from app.routes import airport_transfer_partner_stops_patch  # noqa: F401
from app.routes import dropoff_routes  # noqa: F401
from app.routes import client_error_log_routes  # noqa: F401
from app.routes import admin_product_rental_routes  # noqa: F401
from app.routes import rental_routes  # noqa: F401
from app.routes import public_rental_structured_data_patch  # noqa: F401
from app.routes import master_tier_rental_routes  # noqa: F401
from app.routes import vendor_unit_calendar_routes  # noqa: F401
from app.routes import public_transportation_structured_data_patch  # noqa: F401
from app.routes import public_home_fast_patch  # noqa: F401
from app.routes import public_home_section_cache_patch  # noqa: F401
from app.routes import public_home_package_link_patch  # noqa: F401
from app.routes import public_explore_experience  # noqa: F401
from app.routes import public_explore_experience_structured_data_patch  # noqa: F401
from app.routes import public_home_autocomplete_patch  # noqa: F401
from app.routes import public_home_mobile_search_patch  # noqa: F401
from app.routes import public_home_structured_data_patch  # noqa: F401
from app.routes import public_why_choose  # noqa: F401
from app.routes import public_destinations_progressive_patch  # noqa: F401
from app.routes import public_destination_detail_gallery_patch  # noqa: F401
from app.routes import public_destination_render_blocking_patch  # noqa: F401
from app.routes import public_destination_shared_nav_patch  # noqa: F401
from app.routes import public_destination_image_variant_patch  # noqa: F401
from app.routes import public_custom_package_routes  # noqa: F401
from app.routes import public_custom_package_destination_shimmer_patch  # noqa: F401
from app.routes import public_custom_package_auto_add_patch  # noqa: F401
from app.routes import public_custom_package_mapbox_fix  # noqa: F401
from app.routes import public_custom_package_no_ferry_fix  # noqa: F401
from app.routes import public_custom_package_marker_patch  # noqa: F401
from app.routes import public_custom_package_one_day_print_patch  # noqa: F401
from app.routes import public_custom_package_route_legs_ui_patch  # noqa: F401
from app.routes import public_custom_package_mobile_summary_spacing_patch  # noqa: F401
from app.routes import public_custom_package_coordinate_debug  # noqa: F401
from app.routes import public_custom_package_structured_data_patch  # noqa: F401
from app.routes import public_package_routes  # noqa: F401
from app.routes import public_packages_structured_data_patch  # noqa: F401
from app.routes import public_curated_package_detail_patch  # noqa: F401
from app.routes import public_package_route_order_fix  # noqa: F401
from app.routes import payment_routes  # noqa: F401
from app.routes import payment_english_patch  # noqa: F401
from app.routes import rental_image_patch  # noqa: F401
from app.routes import payment_method_config_routes  # noqa: F401
from app.routes import checkout_routes  # noqa: F401
from app.routes import xendit_payment_patch  # noqa: F401
from app.routes import xendit_webhook_routes  # noqa: F401
from app.routes import doku_webhook_routes  # noqa: F401
from app.routes import payment_gateway_patch  # noqa: F401
from app.routes import admin_master_data_context_patch  # noqa: F401
importlib.import_module("app.routes.admin_" + "security")
from app.routes import admin_driver_pages  # noqa: F401
from app.routes import admin_driver_detail_redirect_patch  # noqa: F401
from app.routes import driver_public_registration_mount_patch  # noqa: F401
from app.routes import driver_onboarding_mount_patch  # noqa: F401
from app.routes import driver_onboarding_bank_patch  # noqa: F401
from app.routes import admin_package_route_ordering  # noqa: F401
from app.routes import admin_vendor_delete_patch  # noqa: F401
from app.routes import admin_product_delete_patch  # noqa: F401
from app.routes import admin_vendor_product_form_basic_patch  # noqa: F401
from app.routes import admin_package_delete_patch  # noqa: F401
from app.routes import admin_curated_package_patch  # noqa: F401
from app.routes import admin_curated_package_images_patch  # noqa: F401
from app.routes import admin_curated_package_upload_ui_patch  # noqa: F401
from app.routes import admin_sacred_union_seed_patch  # noqa: F401
from app.routes import admin_destination_area_ai  # noqa: F401
from app.routes import admin_destination_area_assignment  # noqa: F401
from app.routes import admin_destination_areas  # noqa: F401
from app.routes import admin_property_partner_routes  # noqa: F401
from app.routes import admin_property_airport_transfer_partner_routes  # noqa: F401
from app.routes import admin_property_publication_sync_patch  # noqa: F401
from app.routes import user_auth_mount_patch  # noqa: F401
from app.routes import public_legal_mount_patch  # noqa: F401


def _prepend_adminlte_admin_routes() -> None:
    """Make AdminLTE MVP admin routes win over legacy admin routes."""
    try:
        from app.routes import admin_products as _admin_products
        from app.routes import admin_vendor_products as _admin_vendor_products
        from app.routes import admin_bookings as _admin_bookings
        from app.routes import admin_payments as _admin_payments
        from app.routes import admin_payment_methods as _admin_payment_methods
        from app.routes import admin_destinations as _admin_destinations
        from app.routes import admin_destination_children as _admin_destination_children
        from app.routes import admin_destination_area_ai as _admin_destination_area_ai
        from app.routes import admin_destination_area_assignment as _admin_destination_area_assignment
        from app.routes import admin_destination_areas as _admin_destination_areas
        from app.routes import admin_property_partner_routes as _admin_property_partner_routes
        from app.routes import admin_property_airport_transfer_partner_routes as _admin_property_airport_transfer_partner_routes
    except Exception:
        return

    merged_routes = []
    seen = set()
    for route in [
        *_admin_destination_area_ai.router.routes,
        *_admin_destination_area_assignment.router.routes,
        *_admin_destination_areas.router.routes,
        *_admin_destination_children.router.routes,
        *_admin_destinations.router.routes,
        *_admin_payment_methods.router.routes,
        *_admin_bookings.router.routes,
        *_admin_vendor_products.router.routes,
        *_admin_property_airport_transfer_partner_routes.router.routes,
        *_admin_property_partner_routes.router.routes,
        *_admin_products.router.routes,
    ]:
        key = (getattr(route, "path", None), tuple(sorted(getattr(route, "methods", []) or [])))
        if key in seen:
            continue
        seen.add(key)
        merged_routes.append(route)

    _admin_products.router.routes = merged_routes


_prepend_adminlte_admin_routes()
