from __future__ import annotations

from app.routes import admin_products, driver_public_registration

existing = {
    (getattr(route, "path", ""), tuple(sorted(getattr(route, "methods", []) or [])))
    for route in admin_products.router.routes
}

for route in reversed(driver_public_registration.router.routes):
    key = (getattr(route, "path", ""), tuple(sorted(getattr(route, "methods", []) or [])))
    if key not in existing:
        admin_products.router.routes.insert(0, route)
        existing.add(key)
