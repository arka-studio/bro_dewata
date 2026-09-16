from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi.testclient import TestClient

from app.routes import public_home_structured_data_patch
from app.routes.public_home_seo_content_patch import (
    SEO_CONTENT_MARKER,
    inject_homepage_seo_content,
    install_homepage_seo_content_patch,
)


def test_homepage_seo_content_injects_navigation_and_content_once():
    html = '''<html><body><nav class="desktop-nav">
    <a class="nav-link" href="/">Home</a>
    <a class="nav-link" href="/transportation">Transportation</a>
    <a class="nav-link" href="/packages">Packages</a>
    </nav><nav class="mobile-nav">
    <a class="nav-link" href="/packages">Packages</a>
    </nav><main>Existing homepage</main></body></html>'''

    updated = inject_homepage_seo_content(html)

    assert updated.count('href="/transportation/airport-transfer"') == 3
    assert updated.count('<strong><a href="/transportation/airport-transfer/') == 3
    assert updated.count('<strong><a href="/packages">Bali tour packages</a></strong>') == 1
    assert SEO_CONTENT_MARKER in updated
    assert "Private Driver Bali" in updated
    assert "Bali Tour Packages" in updated
    assert updated.count(SEO_CONTENT_MARKER) == 1
    assert 'style="' not in updated
    assert 'class="section-copy"' in updated

    assert inject_homepage_seo_content(updated) == updated


def test_homepage_seo_route_preserves_existing_response_content(monkeypatch):
    async def fake_existing_homepage(_request):
        return HTMLResponse(
            '<html><head><script type="application/ld+json">{}</script></head>'
            '<body><nav class="desktop-nav">'
            '<a class="nav-link" href="/">Home</a>'
            '<a class="nav-link" href="/transportation">Transportation</a>'
            '<a class="nav-link" href="/packages">Packages</a>'
            '</nav><nav class="mobile-nav">'
            '<a class="nav-link" href="/packages">Packages</a>'
            '</nav><main><div hx-get="/home/sections/destinations"></div></main></body></html>'
        )

    monkeypatch.setattr(
        public_home_structured_data_patch,
        "homepage_structured_data_patch",
        fake_existing_homepage,
    )

    app = FastAPI()
    install_homepage_seo_content_patch(app)

    response = TestClient(app).get("/")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert response.headers["content-length"] == str(len(response.content))
    assert response.text.count('href="/transportation/airport-transfer"') == 3
    assert response.text.count(SEO_CONTENT_MARKER) == 1
    assert '<script type="application/ld+json">{}</script>' in response.text
    assert 'hx-get="/home/sections/destinations"' in response.text
    assert 'href="/transportation/airport-transfer/uluwatu"' in response.text
