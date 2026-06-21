"""Mount public Firebase user auth routes onto the already-registered root router.

main.py currently includes admin_packages.router without a prefix, and several public
routes piggyback on that router. This keeps the auth integration isolated without
changing the larger main.py file.
"""

from app.routes import admin_packages
from app.routes.user_auth import router as user_auth_router

admin_packages.router.include_router(user_auth_router, tags=["User Auth"])
