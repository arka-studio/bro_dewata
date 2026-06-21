"""
Public user session utilities.

This module is intentionally separate from app.core.auth because Firebase Auth
is used only for public/customer users. Admin and vendor authentication continue
to use the existing brod_access_token cookie flow.
"""

from datetime import datetime, timedelta, timezone

from jose import JWTError, jwt

from app.core.config import settings

USER_COOKIE_NAME = "brod_user_access_token"
USER_SESSION_EXPIRE_DAYS = 14
USER_COOKIE_MAX_AGE = USER_SESSION_EXPIRE_DAYS * 24 * 60 * 60
ALGORITHM = "HS256"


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


def should_use_secure_cookie() -> bool:
    """Use secure cookies in production / HTTPS environments."""
    return settings.APP_ENV.lower() == "production" or settings.BASE_URL.startswith("https://")
