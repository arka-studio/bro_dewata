from __future__ import annotations

from app.routes import public_custom_package_routes as base_routes

# Keep the custom itinerary builder aligned with the public destination quality rule:
# only show destinations with rating >= 4.0, reviews >= 50, and at least one image.
base_routes.CUSTOM_DESTINATION_MIN_REVIEWS = 50
