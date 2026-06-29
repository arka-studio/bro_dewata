from __future__ import annotations

from fastapi import Request
from fastapi.responses import HTMLResponse

from app.routes import admin_packages
from app.routes.public_home_fast_patch import home_dynamic_section

router = admin_packages.router


@router.get("/home/sections/{section_name}", response_class=HTMLResponse, tags=["Pages"])
async def cached_home_dynamic_section(section_name: str, request: Request):
    response = await home_dynamic_section(section_name, request)

    if 200 <= getattr(response, "status_code", 200) < 300:
        response.headers["Cache-Control"] = "public, max-age=60, stale-while-revalidate=300"
        try:
            del response.headers["Pragma"]
        except KeyError:
            pass

    return response


# Make this cache-aware wrapper win over the original /home/sections/{section_name} route.
if router.routes:
    new_route = router.routes.pop()
    for index, route in enumerate(router.routes):
        if getattr(route, "path", None) == "/home/sections/{section_name}":
            router.routes.insert(index, new_route)
            break
    else:
        router.routes.append(new_route)
