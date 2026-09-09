"""Install the full public sitemap endpoint.

Replaces /sitemap.xml with a complete builder that includes:
- static pages
- airport-transfer destinations
- destination areas
- category landings
- destination details with rating >= 4.5 and reviews >= 30
"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.responses import Response
from fastapi.routing import APIRoute

from app.core.sitemap_builder import build_sitemap_xml


def install_airport_transfer_sitemap(app: FastAPI) -> None:
    """Replace the existing /sitemap.xml route with the full sitemap builder."""
    if getattr(app.state, "airport_transfer_sitemap_installed", False):
        return

    for index, route in enumerate(app.router.routes):
        if getattr(route, "path", None) != "/sitemap.xml" or not isinstance(route, APIRoute):
            continue

        async def sitemap_endpoint():
            xml = await build_sitemap_xml()
            return Response(content=xml, media_type="application/xml")

        app.router.routes[index] = APIRoute(
            path=route.path,
            endpoint=sitemap_endpoint,
            methods=["GET"],
            name=route.name,
            include_in_schema=False,
        )
        app.state.airport_transfer_sitemap_installed = True
        return

    raise RuntimeError("/sitemap.xml route not found")
