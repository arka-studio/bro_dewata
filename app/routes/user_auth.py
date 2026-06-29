"""
Public user authentication routes powered by Firebase Auth.

Scope guard:
- This router is only for public/customer users.
- It does not protect any customer page yet.
- Admin/vendor auth must continue using app.routes.admin and app.core.auth.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field

from app.core.config import settings
from app.core.database import get_collection
from app.core.user_session import (
    USER_COOKIE_MAX_AGE,
    USER_COOKIE_NAME,
    create_user_access_token,
    should_use_secure_cookie,
)
from app.services.firebase_user_auth_service import (
    FirebaseUserAuthError,
    verify_firebase_id_token,
)
from app.services.google_user_auth_service import (
    GoogleUserAuthError,
    verify_google_token,
)

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")


class FirebaseSessionRequest(BaseModel):
    id_token: str = Field(..., min_length=10)
    next: str | None = "/"


class GoogleSessionRequest(BaseModel):
    credential: str | None = Field(default=None, min_length=10)
    token: str | None = Field(default=None, min_length=10)
    next: str | None = "/"

    def raw_token(self) -> str:
        return (self.credential or self.token or "").strip()


def _safe_next_url(value: str | None) -> str:
    """Allow only local public redirects. Never redirect public auth into admin."""
    candidate = (value or "/").strip()
    if not candidate.startswith("/") or candidate.startswith("//"):
        return "/"
    if candidate.startswith("/admin"):
        return "/"
    return candidate


def _firebase_web_config() -> dict[str, str]:
    return {
        "apiKey": settings.FIREBASE_WEB_API_KEY,
        "authDomain": settings.FIREBASE_AUTH_DOMAIN,
        "projectId": settings.FIREBASE_PROJECT_ID,
        "appId": settings.FIREBASE_APP_ID,
        "messagingSenderId": settings.FIREBASE_MESSAGING_SENDER_ID,
    }


def _google_fedcm_config() -> dict[str, Any]:
    client_id = (settings.GOOGLE_OAUTH_CLIENT_ID or "").strip()
    config_url = (
        settings.GOOGLE_FEDCM_CONFIG_URL
        or "https://accounts.google.com/gsi/fedcm.json"
    ).strip()
    return {
        "available": bool(client_id),
        "clientId": client_id,
        "configURL": config_url,
    }


def _auth_context(
    request: Request,
    *,
    page_title: str,
    headline: str,
    subtitle: str,
    auth_mode: str,
    next_url: str = "/",
    show_social: bool = True,
) -> dict[str, Any]:
    return {
        "request": request,
        "page_title": page_title,
        "headline": headline,
        "subtitle": subtitle,
        "auth_mode": auth_mode,
        "next_url": _safe_next_url(next_url),
        "show_social": show_social,
        "firebase_config": _firebase_web_config(),
    }


@router.get("/api/auth/google-config", summary="Return public Google FedCM web config")
async def google_fedcm_web_config():
    return _google_fedcm_config()


@router.get("/login", response_class=HTMLResponse, summary="Public user login page")
async def user_login_page(
    request: Request,
    next: str = Query(default="/"),
):
    return templates.TemplateResponse(
        "auth/user_login.html",
        _auth_context(
            request,
            page_title="Login - Bro Dewata",
            headline="Welcome back",
            subtitle="Login to continue your Bali journey.",
            auth_mode="login",
            next_url=next,
            show_social=True,
        ),
    )


@router.get("/register", response_class=HTMLResponse, summary="Public user register page")
async def user_register_page(
    request: Request,
    next: str = Query(default="/"),
):
    return templates.TemplateResponse(
        "auth/user_register.html",
        _auth_context(
            request,
            page_title="Register - Bro Dewata",
            headline="Create your account",
            subtitle="Save your details and prepare for a smoother Bali experience.",
            auth_mode="register",
            next_url=next,
            show_social=True,
        ),
    )


@router.get("/forgot-password", response_class=HTMLResponse, summary="Public user forgot password page")
async def user_forgot_password_page(request: Request):
    return templates.TemplateResponse(
        "auth/user_forgot_password.html",
        _auth_context(
            request,
            page_title="Reset Password - Bro Dewata",
            headline="Reset your password",
            subtitle="Enter your email and Firebase will send a secure reset link.",
            auth_mode="forgot-password",
            next_url="/login",
            show_social=False,
        ),
    )


@router.post("/auth/firebase/session", summary="Create public user session from Firebase ID token")
async def create_firebase_user_session(payload: FirebaseSessionRequest):
    try:
        firebase_user = verify_firebase_id_token(payload.id_token)
    except FirebaseUserAuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc

    now = datetime.now(timezone.utc)
    email = firebase_user.get("email")
    name = firebase_user.get("name") or (email.split("@")[0] if email else "Bro Dewata User")
    redirect_to = _safe_next_url(payload.next)

    users_col = get_collection("users")
    await users_col.update_one(
        {"firebase_uid": firebase_user["uid"]},
        {
            "$set": {
                "firebase_uid": firebase_user["uid"],
                "email": email,
                "full_name": name,
                "photo_url": firebase_user.get("picture"),
                "provider": firebase_user.get("provider"),
                "provider_identities": firebase_user.get("provider_identities") or {},
                "email_verified": bool(firebase_user.get("email_verified")),
                "role": "user",
                "is_active": True,
                "updated_at": now,
                "last_login_at": now,
            },
            "$setOnInsert": {
                "created_at": now,
            },
        },
        upsert=True,
    )

    token = create_user_access_token(
        {
            "sub": firebase_user["uid"],
            "role": "user",
            "email": email,
            "name": name,
        }
    )

    response = JSONResponse(
        {
            "ok": True,
            "redirect_to": redirect_to,
            "user": {
                "uid": firebase_user["uid"],
                "email": email,
                "name": name,
                "email_verified": bool(firebase_user.get("email_verified")),
            },
        }
    )
    response.set_cookie(
        key=USER_COOKIE_NAME,
        value=token,
        httponly=True,
        secure=should_use_secure_cookie(),
        samesite="lax",
        max_age=USER_COOKIE_MAX_AGE,
    )
    return response


@router.post("/api/auth/verify-token", summary="Create public user session from Google ID token")
async def create_google_user_session(payload: GoogleSessionRequest):
    raw_token = payload.raw_token()
    if not raw_token:
        raise HTTPException(status_code=422, detail="credential or token is required.")

    try:
        google_user = verify_google_token(raw_token)
    except GoogleUserAuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc

    now = datetime.now(timezone.utc)
    email = google_user.get("email")
    name = google_user.get("name") or (email.split("@")[0] if email else "Bro Dewata User")
    redirect_to = _safe_next_url(payload.next)
    google_sub = google_user["google_sub"]

    users_col = get_collection("users")
    if email and google_user.get("email_verified"):
        lookup_filter: dict[str, Any] = {
            "$or": [
                {"google_sub": google_sub},
                {"auth_providers.google.sub": google_sub},
                {"email": email},
            ]
        }
    else:
        lookup_filter = {"google_sub": google_sub}

    await users_col.update_one(
        lookup_filter,
        {
            "$set": {
                "google_sub": google_sub,
                "auth_providers.google": {
                    "sub": google_sub,
                    "hd": google_user.get("hd"),
                },
                "email": email,
                "full_name": name,
                "photo_url": google_user.get("picture"),
                "provider": "google",
                "provider_identities": google_user.get("provider_identities") or {},
                "email_verified": bool(google_user.get("email_verified")),
                "role": "user",
                "is_active": True,
                "updated_at": now,
                "last_login_at": now,
            },
            "$setOnInsert": {
                "created_at": now,
            },
        },
        upsert=True,
    )

    token = create_user_access_token(
        {
            "sub": google_sub,
            "role": "user",
            "email": email,
            "name": name,
            "provider": "google",
        }
    )

    response = JSONResponse(
        {
            "ok": True,
            "redirect_to": redirect_to,
            "user": {
                "uid": google_sub,
                "email": email,
                "name": name,
                "email_verified": bool(google_user.get("email_verified")),
            },
        }
    )
    response.set_cookie(
        key=USER_COOKIE_NAME,
        value=token,
        httponly=True,
        secure=should_use_secure_cookie(),
        samesite="lax",
        max_age=USER_COOKIE_MAX_AGE,
    )
    return response


@router.post("/auth/logout", summary="Clear public user session")
async def public_user_logout_api():
    response = JSONResponse({"ok": True})
    response.delete_cookie(key=USER_COOKIE_NAME)
    return response


@router.get("/logout", include_in_schema=False)
async def public_user_logout_page():
    response = RedirectResponse(url="/", status_code=302)
    response.delete_cookie(key=USER_COOKIE_NAME)
    return response
