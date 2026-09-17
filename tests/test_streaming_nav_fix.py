from fastapi import FastAPI
from fastapi.responses import StreamingResponse
from fastapi.testclient import TestClient

from app.routes.public_nav_airport_transfer_patch import NAV_MARKER, install_public_nav_airport_transfer_patch


def test_nav_patch_handles_streaming_html():
    app = FastAPI()
    install_public_nav_airport_transfer_patch(app)

    @app.get('/')
    async def home():
        async def stream():
            yield b'<nav class="bd-desktop-nav"><a class="bd-nav-link" href="/packages">Packages</a></nav>'
        return StreamingResponse(stream(), media_type='text/html')

    response = TestClient(app).get('/')
    assert response.status_code == 200
    assert response.text.count('href="/transportation/airport-transfer"') == 1
    assert NAV_MARKER in response.text
