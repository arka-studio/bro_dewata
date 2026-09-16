from fastapi import FastAPI
from fastapi.responses import StreamingResponse
from fastapi.testclient import TestClient

from app.routes.public_nav_airport_transfer_patch import (
    NAV_MARKER,
    inject_airport_transfer_nav,
    install_public_nav_airport_transfer_patch,
)


def _navbar_html() -> str:
    return (
        '<nav class="bd-desktop-nav" aria-label="Main navigation">'
        '<a class="bd-nav-link active" href="/">Home</a>'
        '<a class="bd-nav-link" href="/transportation">Transportation</a>'
        '<a class="bd-nav-link" href="/packages">Packages</a>'
        '</nav>'
        '<nav id="mobile-menu" class="bd-nav-container bd-mobile-nav" aria-label="Mobile navigation">'
        '<a class="bd-nav-link active" href="/">Home</a>'
        '<a class="bd-nav-link" href="/transportation">Transportation</a>'
        '<a class="bd-nav-link" href="/packages">Packages</a>'
        '</nav>'
    )


def test_injects_airport_transfer_into_desktop_and_mobile_nav():
    html = _navbar_html()
    updated = inject_airport_transfer_nav(html)

    assert updated.count('href="/transportation/airport-transfer"') == 2
    assert updated.count("Airport Transfer") == 2
    assert updated.count('href="/packages"') == 2
    assert NAV_MARKER in updated


def test_preserves_active_packages_class():
    html = '<nav class="bd-desktop-nav"><a class="bd-nav-link active" href="/packages">Packages</a></nav>'

    result = inject_airport_transfer_nav(html)

    assert '<a class="bd-nav-link" href="/transportation/airport-transfer">Airport Transfer</a>' in result
    assert '<a class="bd-nav-link active" href="/packages">Packages</a>' in result


def test_is_idempotent():
    html = '<nav class="bd-desktop-nav"><a class="bd-nav-link" href="/packages">Packages</a></nav>'

    once = inject_airport_transfer_nav(html)
    twice = inject_airport_transfer_nav(once)

    assert twice == once


def test_middleware_patches_streaming_html_response():
    app = FastAPI()
    install_public_nav_airport_transfer_patch(app)

    @app.get('/')
    async def home():
        async def stream():
            yield _navbar_html().encode('utf-8')

        return StreamingResponse(stream(), media_type='text/html')

    client = TestClient(app)
    response = client.get('/')

    assert response.status_code == 200
    assert response.text.count('href="/transportation/airport-transfer"') == 2
    assert NAV_MARKER in response.text
