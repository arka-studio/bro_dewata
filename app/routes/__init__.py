# app/routes package

# Register extension routes that attach themselves to existing routers.
try:
    from app.routes import airport_transfer_booking_routes  # noqa: F401
except Exception:
    pass

try:
    from app.routes import dropoff_routes  # noqa: F401
except Exception:
    pass

try:
    from app.routes import admin_product_rental_routes  # noqa: F401
except Exception:
    pass

try:
    from app.routes import rental_routes  # noqa: F401
except Exception:
    pass
