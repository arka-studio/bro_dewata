"""
Firebase Auth service for public/customer users.

Admin and vendor login remain on the existing MongoDB password + JWT flow.
This service only verifies Firebase ID tokens received from public auth pages.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

from firebase_admin import auth, credentials, get_app, initialize_app

from app.core.config import settings


class FirebaseUserAuthError(ValueError):
    """Raised when Firebase user auth cannot verify an ID token."""


_REQUIRED_ADMIN_SETTINGS = [
    "FIREBASE_PROJECT_ID",
    "FIREBASE_CLIENT_EMAIL",
    "FIREBASE_PRIVATE_KEY",
]


def _get_setting(name: str) -> str:
    return str(getattr(settings, name, "") or "").strip()


def _missing_admin_settings() -> list[str]:
    return [name for name in _REQUIRED_ADMIN_SETTINGS if not _get_setting(name)]


def _credentials_path() -> Path | None:
    raw_path = _get_setting("FIREBASE_ADMIN_CREDENTIALS_PATH")
    if not raw_path:
        return None
    path = Path(raw_path)
    if not path.is_absolute():
        path = Path.cwd() / path
    return path


@lru_cache(maxsize=1)
def get_firebase_admin_app():
    """Return the default Firebase Admin app, initializing it on first use."""
    try:
        return get_app()
    except ValueError:
        pass

    credentials_path = _credentials_path()
    if credentials_path and credentials_path.is_file():
        cred = credentials.Certificate(str(credentials_path))
        project_id = _get_setting("FIREBASE_PROJECT_ID")
        if project_id:
            return initialize_app(cred, {"projectId": project_id})
        return initialize_app(cred)

    missing = _missing_admin_settings()
    if missing:
        raise FirebaseUserAuthError(
            "Firebase Admin is not configured. Missing credential file or env: " + ", ".join(missing)
        )

    private_key = _get_setting("FIREBASE_PRIVATE_KEY").replace("\\n", "\n")
    service_account = {
        "type": "service_account",
        "project_id": _get_setting("FIREBASE_PROJECT_ID"),
        "private_key_id": _get_setting("FIREBASE_PRIVATE_KEY_ID"),
        "private_key": private_key,
        "client_email": _get_setting("FIREBASE_CLIENT_EMAIL"),
        "client_id": _get_setting("FIREBASE_CLIENT_ID"),
        "auth_uri": "https://accounts.google.com/o/oauth2/auth",
        "token_uri": "https://oauth2.googleapis.com/token",
        "auth_provider_x509_cert_url": "https://www.googleapis.com/oauth2/v1/certs",
        "client_x509_cert_url": _get_setting("FIREBASE_CLIENT_CERT_URL"),
    }

    cred = credentials.Certificate(service_account)
    return initialize_app(cred, {"projectId": _get_setting("FIREBASE_PROJECT_ID")})


def _normalize_firebase_user(decoded_token: dict[str, Any]) -> dict[str, Any]:
    firebase_claims = decoded_token.get("firebase") or {}
    identities = firebase_claims.get("identities") or {}

    uid = decoded_token.get("uid") or decoded_token.get("sub")
    if not uid:
        raise FirebaseUserAuthError("Firebase token does not contain a uid.")

    email = decoded_token.get("email")
    name = decoded_token.get("name")
    picture = decoded_token.get("picture")
    provider = firebase_claims.get("sign_in_provider") or "firebase"

    return {
        "uid": uid,
        "email": email.lower().strip() if isinstance(email, str) else None,
        "name": name.strip() if isinstance(name, str) and name.strip() else None,
        "picture": picture,
        "provider": provider,
        "provider_identities": identities,
        "email_verified": bool(decoded_token.get("email_verified", False)),
        "raw_claims": decoded_token,
    }


def verify_firebase_id_token(id_token: str) -> dict[str, Any]:
    """Verify a Firebase ID token and return normalized public user data."""
    if not id_token or not id_token.strip():
        raise FirebaseUserAuthError("Firebase ID token is required.")

    try:
        firebase_app = get_firebase_admin_app()
        decoded = auth.verify_id_token(id_token.strip(), app=firebase_app, check_revoked=True)
    except FirebaseUserAuthError:
        raise
    except Exception as exc:  # firebase-admin raises several auth-specific exceptions
        raise FirebaseUserAuthError("Invalid Firebase ID token.") from exc

    return _normalize_firebase_user(decoded)
