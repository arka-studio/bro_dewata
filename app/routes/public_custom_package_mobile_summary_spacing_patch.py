from __future__ import annotations

from fastapi import Request
from fastapi.responses import HTMLResponse

from app.routes import admin_packages
from app.routes.public_custom_package_route_legs_ui_patch import custom_package_builder_route_legs_ui_patch

router = admin_packages.router

_MOBILE_SUMMARY_SPACING_CSS = r"""
<style id="bd-custom-mobile-summary-spacing-fix">
  @media(max-width:640px){
    #review.summary .summary-card #print-itinerary.btn,
    #review.summary .summary-card #submit-request.btn,
    #review.summary .summary-card #wa-link.btn{display:flex!important;width:100%!important;margin-left:0!important;margin-right:0!important}
    #review.summary .summary-card #print-itinerary{margin-top:20px!important;margin-bottom:16px!important}
    #review.summary .summary-card #submit-request{margin-top:0!important;margin-bottom:16px!important}
    #review.summary .summary-card #wa-link{margin-top:0!important;margin-bottom:0!important}
    #review.summary .summary-card .route-legs-panel{margin-bottom:22px!important}
    #review.summary .summary-card .one-day-gate{margin-bottom:18px!important}
  }
</style>
"""


def _inject_mobile_summary_spacing(html: str) -> str:
    if "bd-custom-mobile-summary-spacing-fix" not in html:
        html = html.replace("</head>", f"{_MOBILE_SUMMARY_SPACING_CSS}\n</head>")
    return html


@router.get("/packages/custom", response_class=HTMLResponse, tags=["Public Custom Package"])
async def custom_package_builder_mobile_summary_spacing_patch(request: Request):
    response = await custom_package_builder_route_legs_ui_patch(request)
    body = getattr(response, "body", b"")
    html = body.decode("utf-8") if isinstance(body, (bytes, bytearray)) else str(body)
    return HTMLResponse(content=_inject_mobile_summary_spacing(html), status_code=response.status_code)


# Keep this final public custom package patch first so it wins over earlier overrides.
if router.routes:
    mobile_summary_spacing_route = router.routes.pop()
    router.routes.insert(0, mobile_summary_spacing_route)
