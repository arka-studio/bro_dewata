"""
Admin router — login, dashboard, logout.

All routes prefixed /admin (registered in main.py).
Authentication: JWT stored in an HTTP-only cookie (brod_access_token).
"""

from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app.core.auth import COOKIE_NAME, require_admin
from app.core.database import get_collection
from app.core.security import (
    ACCESS_TOKEN_EXPIRE_MINUTES,
    create_access_token,
    verify_password,
)

router     = APIRouter()
templates  = Jinja2Templates(directory="app/templates")

_LOGIN_URL  = "/admin/login"
_DASH_URL   = "/admin/dashboard"
_COOKIE_MAX = ACCESS_TOKEN_EXPIRE_MINUTES * 60   # seconds
_ADMINLTE_ASSET_DIR = Path("app/static/adminlte").resolve()


@router.get("/assets/adminlte/{asset_path:path}", include_in_schema=False)
async def adminlte_asset(asset_path: str):
    """Serve AdminLTE assets copied under app/static/adminlte."""
    target_path = (_ADMINLTE_ASSET_DIR / asset_path).resolve()

    try:
        target_path.relative_to(_ADMINLTE_ASSET_DIR)
    except ValueError:
        raise HTTPException(status_code=404)

    if not target_path.is_file():
        raise HTTPException(status_code=404)

    return FileResponse(target_path)


@router.get("/", include_in_schema=False)
async def admin_root_redirect():
    """Redirect /admin to /admin/login."""
    return RedirectResponse(url=_LOGIN_URL)


# ── GET /admin/login ──────────────────────────────────────────────────────────

@router.get("/login", response_class=HTMLResponse, summary="Admin login page")
async def admin_login_page(
    request: Request,
    error: str | None = None,
    next:  str | None = None,
):
    """Render the login form. Redirect to dashboard if already authenticated."""
    # If already logged in → go straight to dashboard
    token = request.cookies.get(COOKIE_NAME)
    if token:
        from app.core.security import decode_access_token
        try:
            payload = decode_access_token(token)
            # Only auto-redirect if the user is an admin
            if payload.get("role") in ["admin", "super_admin"]:
                if payload.get("force_password_change") is True:
                    return RedirectResponse(url="/admin/security/change-password?force=1", status_code=302)
                return RedirectResponse(url=_DASH_URL, status_code=302)
        except ValueError:
            pass

    return templates.TemplateResponse(
        "auth/login.html",
        {"request": request, "title": "Admin Login — Bro Dewata",
         "error": error, "next": next},
    )


# ── POST /admin/login ─────────────────────────────────────────────────────────

@router.post("/login", summary="Process admin login")
async def admin_login_post(
    request:  Request,
    email:    str = Form(default=""),
    password: str = Form(default=""),
    next:     str = Form(default="/admin/dashboard"),
):
    """
    Verify credentials against admin_users collection.
    On success → issue JWT cookie and redirect to dashboard.
    On failure → redirect back to login with error message.
    """
    email_clean = (email or "").lower().strip()
    if not email_clean or not password:
        return RedirectResponse(
            url=f"{_LOGIN_URL}?error=Please+enter+both+email+and+password",
            status_code=302,
        )

    col = get_collection("admin_users")
    user = await col.find_one({"email": email_clean})

    role = "admin"
    name = "Admin"
    is_vendor = False

    if user:
        role = user.get("role", "admin")
        name = user.get("full_name", "Admin")
    else:
        # Check vendors collection
        col = get_collection("vendors")
        user = await col.find_one({"email": email_clean})
        if user:
            role = "vendor"
            name = user.get("name", "Vendor")
            is_vendor = True

    # Credential check
    if not user or not user.get("is_active"):
        return RedirectResponse(
            url=f"{_LOGIN_URL}?error=Invalid+email+or+password",
            status_code=302,
        )

    if not verify_password(password, user["hashed_password"]):
        return RedirectResponse(
            url=f"{_LOGIN_URL}?error=Invalid+email+or+password",
            status_code=302,
        )

    # Issue JWT
    payload = {
        "sub": user["email"],
        "role": role,
        "name": name,
    }
    if is_vendor:
        payload["slug"] = user.get("slug")
        payload["vendor_type"] = user.get("vendor_type")
    else:
        payload["admin_id"] = str(user.get("_id"))
        payload["force_password_change"] = user.get("force_password_change") is True
        if user.get("_id"):
            await get_collection("admin_users").update_one(
                {"_id": user.get("_id")},
                {"$set": {"last_login_at": datetime.now(timezone.utc)}},
            )

    token = create_access_token(
        data=payload,
        expires_delta=timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES),
    )

    redirect_to = next if next.startswith("/admin") else _DASH_URL
    if is_vendor:
        redirect_to = "/admin/vendor/profile"
    elif user.get("force_password_change") is True:
        redirect_to = "/admin/security/change-password?force=1"

    response = RedirectResponse(url=redirect_to, status_code=302)
    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        secure=False,            # set True behind HTTPS in production
        max_age=_COOKIE_MAX,
    )
    return response


# ── GET /admin/dashboard ──────────────────────────────────────────────────────

@router.get("/dashboard", response_class=HTMLResponse, summary="Admin dashboard")
async def admin_dashboard(
    request: Request,
    admin:   dict = Depends(require_admin),
):
    """Protected admin dashboard. Requires valid JWT cookie."""
    # Quick stats from MongoDB
    vendors_col  = get_collection("vendors")
    products_col = get_collection("products")
    users_col    = get_collection("admin_users")

    vendor_count  = await vendors_col.count_documents({})
    product_count = await products_col.count_documents({})
    admin_count   = await users_col.count_documents({"is_active": True})

    return templates.TemplateResponse(
        "admin/dashboard.html",
        {
            "request":       request,
            "title":         "Dashboard — Bro Dewata Admin",
            "admin":         admin,
            "vendor_count":  vendor_count,
            "product_count": product_count,
            "admin_count":   admin_count,
        },
    )


@router.get("/experiences", response_class=HTMLResponse, summary="Admin experiences chooser")
async def admin_experiences(
    request: Request,
    admin: dict = Depends(require_admin),
):
    return templates.TemplateResponse(
        "admin/experiences.html",
        {
            "request": request,
            "title": "Experiences - Bro Dewata Admin",
            "admin": admin,
        },
    )


# ── GET /admin/logout ─────────────────────────────────────────────────────────

@router.get("/categories", include_in_schema=False)
async def admin_categories_redirect(request: Request):
    query = f"?{request.url.query}" if request.url.query else ""
    return RedirectResponse(url=f"/admin/master-data/categories{query}", status_code=302)


@router.get("/categories/{path:path}", include_in_schema=False)
async def admin_categories_nested_redirect(request: Request, path: str):
    query = f"?{request.url.query}" if request.url.query else ""
    return RedirectResponse(url=f"/admin/master-data/categories/{path}{query}", status_code=302)


@router.get("/logout", summary="Admin logout")
async def admin_logout():
    """Clear the auth cookie and redirect to login."""
    response = RedirectResponse(url=_LOGIN_URL, status_code=302)
    response.delete_cookie(key=COOKIE_NAME)
    return response
