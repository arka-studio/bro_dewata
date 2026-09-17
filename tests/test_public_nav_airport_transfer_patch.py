from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.responses import StreamingResponse

from app.routes.public_nav_airport_transfer_patch import (
    NAV_MARKER,
    inject_airport_transfer_nav,
    install_public_nav_airport_transfer_patch,
)


def test_injects_airport_transfer_into_desktop_and_mobile_nav():
    html = """
    <nav class="bd-desktop-nav">
      <a class="bd-nav-link" href="/">Home</a>
      <a class="bd-nav-link" href="/transportation">Transportation</a>
      <a class="bd-nav-link" href="/packages">Packages</a>
    </nav>
    <nav id="mobile-menu" class="bd-mobile-nav">
      <a class="bd-nav-link" href="/">Home</a>
      <a class="bd-nav-link" href="/transportation">Transportation</a>
      <a class="bd-nav-link" href="/packages">Packages</a>
    </nav>
    """

    result = inject_airport_transfer_nav(html)

    assert result.count('href="/transportation/airport-transfer"') == 2
    assert result.count("Airport Transfer") == 2
    assert result.count('href="/packages"') == 2
    assert NAV_MARKER in result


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


def test_middleware_patches_streaming_response_html():
    """Regression: production HTML is often a StreamingResponse with body_iterator."""
    app = FastAPI()
    install_public_nav_airport_transfer_patch(app)

    html_payload = (
        '<nav class="bd-desktop-nav">'
        '<a class="bd-nav-link" href="/">Home</a>'
        '<a class="bd-nav-link" href="/transportation">Transportation</a>'
        '<a class="bd-nav-link" href="/packages">Packages</a>'
        "</nav>"
        '<nav id="mobile-menu" class="bd-nav-container bd-mobile-nav">'
        '<a class="bd-nav-link" href="/">Home</a>'
        '<a class="bd-nav-link" href="/transportation">Transportation</a>'
        '<a class="bd-nav-link" href="/packages">Packages</a>'
        "</nav>"
    )

    @app.get("/")
    async def home():
        async def stream():
            yield html_payload.encode("utf-8")

        return StreamingResponse(stream(), media_type="text/html")

    response = TestClient(app).get("/")

    assert response.status_code == 200
    assert response.text.count('href="/transportation/airport-transfer"') == 2
    assert response.text.count("Airport Transfer") == 2
    assert response.text.count('href="/packages"') == 2
    assert NAV_MARKER in response.text
    # Idempotent: no duplicate injection
    assert response.text.count(NAV_MARKER) == 1
