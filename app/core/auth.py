"""
Authentication dependency.

Provides `get_current_admin` — a FastAPI dependency that:
  1. Reads the `brod_access_token` HTTP-only cookie.
  2. Decodes and validates the JWT.
  3. Returns the token payload dict, or redirects to /admin/login on failure.

Usage
-----
    from app.core.auth import require_admin

    @router.get("/dashboard")
    async def dashboard(request: Request, admin=Depends(require_admin)):
        ...
"""

from fastapi import Depends, Request
from fastapi.responses import RedirectResponse

from app.core.security import decode_access_token

COOKIE_NAME = "brod_access_token"
LOGIN_URL   = "/admin/login"
CHANGE_PASSWORD_URL = "/admin/security/change-password"


def get_current_user(request: Request) -> dict:
    """
    Read and validate the JWT cookie.
    Returns payload for any valid authenticated user (Admin or Vendor).
    """
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        raise _redirect_to_login()
    try:
        payload = decode_access_token(token)
    except ValueError:
        raise _redirect_to_login()

    # Store in request state for easy access in templates/routes
    request.state.user = payload
    request.state.admin = payload # For compatibility with existing templates
    return payload


def get_current_admin(request: Request) -> dict:
    """
    Read and validate the JWT cookie, ensuring the user has an ADMIN role.
    """
    payload = get_current_user(request)

    if payload.get("role") not in ["admin", "super_admin"]:
        # Unauthorized for admin routes
        raise _redirect_to_login()

    if payload.get("force_password_change") is True:
        current_path = request.url.path
        allowed_paths = {CHANGE_PASSWORD_URL, "/admin/logout"}
        if current_path not in allowed_paths:
            raise RedirectException(url=f"{CHANGE_PASSWORD_URL}?force=1")

    return payload


class RedirectException(Exception):
    """Custom exception to trigger a redirect from within a dependency."""
    def __init__(self, url: str):
        self.url = url


def _redirect_to_login():
    """Raise a RedirectException to the login page."""
    raise RedirectException(url=LOGIN_URL)


# Aliases for use in route dependencies
require_admin = get_current_admin
require_user  = get_current_user
