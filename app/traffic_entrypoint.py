"""Production entrypoint that adds traffic observability to the existing app."""

from fastapi import Request
from fastapi.responses import Response

from app.main import app
from app.core.airport_transfer_sitemap import install_airport_transfer_sitemap
from app.core.traffic_logging import install_traffic_logging
from app.core.config import settings
from app.routes.public_home_seo_content_patch import install_homepage_seo_content_patch
from app.routes.public_nav_airport_transfer_patch import install_public_nav_airport_transfer_patch


@app.middleware("http")
async def block_semrushbot_in_robots(request: Request, call_next):
    if request.url.path == "/robots.txt":
        base_url = str(settings.BASE_URL or "https://brodewata.com").rstrip("/")
        content = (
            "User-agent: SemrushBot\n"
            "Disallow: /\n\n"
            "User-agent: *\\n"
            "Allow: /\\n"
            "Disallow: /login\\n"
            "Disallow: /register\\n"
            "Disallow: /forgot-password\\n"
            "Disallow: /logout\\n"
            "Disallow: /account/\\n"
            "Disallow: /admin/\\n"
            "Disallow: /api/\\n"
            "Disallow: /auth/\\n"
            "Disallow: /null\\n\\n"
            f"Sitemap: {base_url}/sitemap.xml\\n"
        )
        return Response(content=content, media_type="text/plain")
    return await call_next(request)


install_airport_transfer_sitemap(app)
install_homepage_seo_content_patch(app)
install_public_nav_airport_transfer_patch(app)
install_traffic_logging(app)
