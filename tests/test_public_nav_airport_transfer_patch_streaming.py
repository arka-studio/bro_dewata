import asyncio

from starlette.requests import Request
from starlette.responses import StreamingResponse

from app.routes.public_nav_airport_transfer_patch import public_nav_airport_transfer_patch


async def _streaming_call_next(request: Request):
    async def iterator():
        yield (
            '<nav class="bd-desktop-nav">'
            '<a class="bd-nav-link" href="/packages">Packages</a>'
            '</nav>'
        ).encode()

    return StreamingResponse(iterator(), media_type="text/html")


def test_streaming_response_is_patched():
    response = asyncio.run(
        public_nav_airport_transfer_patch(
            Request({"type": "http", "method": "GET", "path": "/", "headers": []}),
            _streaming_call_next,
        )
    )

    assert response.status_code == 200
    assert response.body.count(b"/transportation/airport-transfer") == 1
