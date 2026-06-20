# app/routes package

from app.routes import airport_transfer_booking_routes  # noqa: F401
from app.routes import dropoff_routes  # noqa: F401
from app.routes import client_error_log_routes  # noqa: F401
from app.routes import admin_product_rental_routes  # noqa: F401
from app.routes import rental_routes  # noqa: F401
from app.routes import master_tier_rental_routes  # noqa: F401
from app.routes import vendor_unit_calendar_routes  # noqa: F401
from app.routes import public_home_fast_patch  # noqa: F401
from app.routes import public_explore_experience  # noqa: F401
from app.routes import public_destinations_progressive_patch  # noqa: F401
from app.routes import public_destination_detail_gallery_patch  # noqa: F401
from app.routes import public_custom_package_routes  # noqa: F401
from app.routes import public_custom_package_quality_patch  # noqa: F401
from app.routes import public_custom_package_destination_shimmer_patch  # noqa: F401
from app.routes import public_custom_package_auto_add_patch  # noqa: F401
from app.routes import public_custom_package_mapbox_fix  # noqa: F401
from app.routes import public_custom_package_no_ferry_fix  # noqa: F401
# Disabled: public_custom_package_page_patch overrides /packages/custom and can break app startup/render context.
# The base public_custom_package_routes module already serves /packages/custom with destination pagination.
from app.routes import public_custom_package_coordinate_debug  # noqa: F401
# Disabled: public_custom_package_final_ui_patch now duplicates UI that lives directly in custom_package_builder.html.
from app.routes import public_package_routes  # noqa: F401
from app.routes import payment_routes  # noqa: F401
from app.routes import admin_package_route_ordering  # noqa: F401
