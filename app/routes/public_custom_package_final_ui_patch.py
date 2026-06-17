from __future__ import annotations

from fastapi import Request
from fastapi.responses import HTMLResponse

from app.routes import admin_packages
from app.routes.public_custom_package_auto_add_patch import custom_package_builder_static_shell_with_auto_add

router = admin_packages.router
_UI_FIX_SCRIPT = '<script src="/static/js/custom_package_location_ui_fix.js?v=20260617c" defer></script>'


def _inject_final_ui_fix(html: str) -> str:
    if "custom_package_location_ui_fix.js" in html:
        return html
    return html.replace("</body>", f"{_UI_FIX_SCRIPT}\n</body>")


@router.get("/packages/custom", response_class=HTMLResponse, tags=["Public Custom Package"])
async def custom_package_builder_with_final_location_ui(request: Request):
    response = await custom_package_builder_static_shell_with_auto_add(request)
    body = getattr(response, "body", b"")
    html = body.decode("utf-8") if isinstance(body, (bytes, bytearray)) else str(body)
    return HTMLResponse(content=_inject_final_ui_fix(html), status_code=response.status_code)


# Put this final UI route before earlier /packages/custom shell routes.
if router.routes:
    shell_route = router.routes.pop()
    router.routes.insert(0, shell_route)
