"""
Google Identity / FedCM token verification for public/customer users.

This service verifies Google ID tokens received from the browser and normalizes
Google claims into the same public user shape expected by the customer session
flow. Admin and vendor authentication are intentionally out of scope.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from google.auth.transport import requests
from google.oauth2 import id_token

from app.core.config import settings


class GoogleUserAuthError(ValueError):
    """Raised when a Google ID token cannot be verified."""


@lru_cache(maxsize=1)
def _google_auth_request() -> requests.Request:
    """Return a cached request object used by google-auth token verification."""
    return requests.Request()


def verify_google_token(token: str) -> dict[str, Any]:
    """Verify a Google OAuth/FedCM ID token and return normalized user data."""
    raw_token = (token or "").strip()
    if not raw_token:
        raise GoogleUserAuthError("Google ID token is required.")

    client_id = (settings.GOOGLE_OAUTH_CLIENT_ID or "").strip()
    if not client_id:
        raise GoogleUserAuthError("GOOGLE_OAUTH_CLIENT_ID is not configured.")

    try:
        idinfo = id_token.verify_oauth2_token(
            raw_token,
            _google_auth_request(),
            client_id,
        )
    except ValueError as exc:
        raise GoogleUserAuthError("Invalid Google ID token.") from exc

    issuer = idinfo.get("iss")
    if issuer not in {"accounts.google.com", "https://accounts.google.com"}:
        raise GoogleUserAuthError("Invalid Google token issuer.")

    google_sub = idinfo.get("sub")
    if not google_sub:
        raise GoogleUserAuthError("Google token does not contain sub.")

    email = idinfo.get("email")
    name = idinfo.get("name")
    picture = idinfo.get("picture")

    return {
        "uid": google_sub,
        "google_sub": google_sub,
        "email": email.lower().strip() if isinstance(email, str) else None,
        "name": name.strip() if isinstance(name, str) and name.strip() else None,
        "picture": picture,
        "provider": "google",
        "provider_identities": {
            "google.com": [email] if isinstance(email, str) and email else [],
        },
        "email_verified": bool(idinfo.get("email_verified", False)),
        "hd": idinfo.get("hd"),
        "raw_claims": idinfo,
    }
