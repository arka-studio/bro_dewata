"""Add published airport-transfer destination URLs to the existing sitemap."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.responses import Response
from fastapi.routing import APIRoute

from app.core.config import settings
from app.core.database import get_collection


async def _airport_transfer_sitemap():
    destinations = await get_collection("airport_transfer_destinations").find(
        {"status": "published"},
        {"slug": 1},
    ).sort("slug", 1).to_list(length=1000)
    base_url = str(settings.BASE_URL or "https://brodewata.com").rstrip("/")
    return [
        f"{base_url}/transportation/airport-transfer/{str(destination.get('slug')).strip()}"
        for destination in destinations
        if str(destination.get("slug") or "").strip()
    ]


def install_airport_transfer_sitemap(app: FastAPI) -> None:
    """Replace the existing sitemap route with an extended equivalent."""
    if getattr(app.state, "airport_transfer_sitemap_installed", False):
        return

    for index, route in enumerate(app.router.routes):
        if getattr(route, "path", None) != "/sitemap.xml" or not isinstance(route, APIRoute):
            continue

        original_endpoint = route.endpoint

        async def sitemap_endpoint(original=original_endpoint):
            response = await original()
            airport_urls = await _airport_transfer_sitemap()
            if not airport_urls:
                return response

            body = getattr(response, "body", b"") or b""
            if isinstance(body, str):
                body = body.encode("utf-8")
            xml = body.decode("utf-8")
            insert = "\n".join(
                f"  <url><loc>{url}</loc></url>" for url in airport_urls
            )
            xml = xml.replace("</urlset>", f"{insert}\n</urlset>", 1)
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
