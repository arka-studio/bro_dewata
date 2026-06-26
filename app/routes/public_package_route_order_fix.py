from __future__ import annotations

from app.routes import admin_packages


def apply_public_package_route_order() -> None:
    routes = list(admin_packages.router.routes)
    indexed = list(enumerate(routes))

    def priority(item):
        index, route = item
        path = getattr(route, "path", "") or ""
        endpoint = getattr(route, "endpoint", None)
        module = getattr(endpoint, "__module__", "") or ""
        if path == "/packages/custom":
            return (0, index)
        if path == "/packages":
            return (1, index)
        if path == "/packages/{slug}" and module.endswith("public_curated_package_detail_patch"):
            return (2, index)
        if path == "/packages/{slug}":
            return (3, index)
        return (10, index)

    indexed.sort(key=priority)
    admin_packages.router.routes = [route for _, route in indexed]


apply_public_package_route_order()
