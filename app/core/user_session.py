"""
Public user session utilities.

This module is intentionally separate from app.core.auth because Firebase Auth
is used only for public/customer users. Admin and vendor authentication continue
to use the existing brod_access_token cookie flow.
"""

from datetime import datetime, timedelta, timezone
from urllib.parse import quote

from fastapi import HTTPException, Request
from jose import JWTError, jwt

from app.core.auth import RedirectException
from app.core.config import settings

USER_COOKIE_NAME = "brod_user_access_token"
USER_SESSION_EXPIRE_DAYS = 14
USER_COOKIE_MAX_AGE = USER_SESSION_EXPIRE_DAYS * 24 * 60 * 60
ALGORITHM = "HS256"
CUSTOMER_LOGIN_URL = "/login"


def create_user_access_token(data: dict, expires_delta: timedelta | None = None) -> str:
    """Create a signed JWT for public user sessions."""
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + (
        expires_delta or timedelta(days=USER_SESSION_EXPIRE_DAYS)
    )
    to_encode.update({"exp": expire, "token_type": "public_user"})
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=ALGORITHM)


def decode_user_access_token(token: str) -> dict:
    """Decode a public user JWT."""
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[ALGORITHM])
    except JWTError as exc:
        raise ValueError("Invalid or expired public user token.") from exc

    if payload.get("token_type") != "public_user":
        raise ValueError("Invalid public user token type.")
    return payload


def _request_next_url(request: Request) -> str:
    """Return the current local URL path + query for post-login redirect."""
    next_url = request.url.path or "/"
    if request.url.query:
        next_url = f"{next_url}?{request.url.query}"
    return next_url


def _customer_login_redirect_url(request: Request) -> str:
    return f"{CUSTOMER_LOGIN_URL}?next={quote(_request_next_url(request), safe='')}"


def _read_customer_payload(request: Request) -> dict:
    token = request.cookies.get(USER_COOKIE_NAME)
    if not token:
        raise ValueError("Customer login is required.")

    payload = decode_user_access_token(token)
    if payload.get("role") != "user":
        raise ValueError("Invalid customer session role.")
    return payload


def get_optional_customer_user(request: Request) -> dict | None:
    """Return the current customer payload, or None when no valid session exists."""
    try:
        payload = _read_customer_payload(request)
    except ValueError:
        return None

    request.state.customer_user = payload
    return payload


def get_current_customer_user(request: Request) -> dict:
    """Require a valid customer session for browser pages, redirecting to login."""
    try:
        payload = _read_customer_payload(request)
    except ValueError:
        raise RedirectException(url=_customer_login_redirect_url(request))

    request.state.customer_user = payload
    return payload


def get_current_customer_user_api(request: Request) -> dict:
    """Require a valid customer session for JSON/API routes."""
    try:
        payload = _read_customer_payload(request)
    except ValueError as exc:
        raise HTTPException(status_code=401, detail="Customer login is required") from exc

    request.state.customer_user = payload
    return payload


def should_use_secure_cookie() -> bool:
    """Use secure cookies in production / HTTPS environments."""
    return settings.APP_ENV.lower() == "production" or settings.BASE_URL.startswith("https://")


# Aliases for use in route dependencies.
require_customer_user = get_current_customer_user
require_customer_user_api = get_current_customer_user_api
