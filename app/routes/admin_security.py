from __future__ import annotations

from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

from bson import ObjectId
from bson.errors import InvalidId
from fastapi import Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app.core.auth import COOKIE_NAME, require_admin
from app.core.database import get_collection
from app.core.security import ACCESS_TOKEN_EXPIRE_MINUTES, create_access_token, hash_password, verify_password
from app.routes import admin as admin_routes

router = admin_routes.router
templates = Jinja2Templates(directory="app/templates")

SECURITY_URL = "/admin/security"
CHANGE_PASSWORD_URL = "/admin/security/change-password"
VALID_ROLES = {"admin", "super_admin"}
COOKIE_MAX_AGE = ACCESS_TOKEN_EXPIRE_MINUTES * 60


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _clean_email(value: str) -> str:
    return (value or "").strip().lower()


def _clean_name(value: str) -> str:
    return " ".join((value or "").strip().split())


def _form_bool(value: str | bool | None) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in {"1", "true", "on", "yes"}


def _redirect(status: str | None = None, error: str | None = None, target: str = SECURITY_URL) -> RedirectResponse:
    params = {}
    if status:
        params["status"] = status
    if error:
        params["error"] = error
    url = f"{target}?{urlencode(params)}" if params else target
    return RedirectResponse(url=url, status_code=303)


def _object_id(value: str) -> ObjectId | None:
    try:
        return ObjectId(value)
    except (InvalidId, TypeError):
        return None


def _format_dt(value) -> str:
    if not value:
        return "-"
    if hasattr(value, "strftime"):
        return value.strftime("%Y-%m-%d %H:%M")
    return str(value)[:19]


def _admin_view(doc: dict) -> dict:
    return {
        "id": str(doc.get("_id")),
        "email": doc.get("email") or "",
        "full_name": doc.get("full_name") or doc.get("name") or "Admin",
        "role": doc.get("role") or "admin",
        "is_active": doc.get("is_active") is not False,
        "force_password_change": doc.get("force_password_change") is True,
        "created_at": _format_dt(doc.get("created_at")),
        "updated_at": _format_dt(doc.get("updated_at")),
        "last_login_at": _format_dt(doc.get("last_login_at")),
    }


async def _current_admin_doc(admin: dict) -> dict | None:
    email = _clean_email(admin.get("sub") or "")
    if not email:
        return None
    return await get_collection("admin_users").find_one({"email": email})


async def _super_admin_count(exclude_id: ObjectId | None = None, active_only: bool = True) -> int:
    query: dict = {"role": "super_admin"}
    if active_only:
        query["is_active"] = {"$ne": False}
    if exclude_id:
        query["_id"] = {"$ne": exclude_id}
    return await get_collection("admin_users").count_documents(query)


def _is_super_admin(admin: dict) -> bool:
    return admin.get("role") == "super_admin"


def _make_admin_token(admin_doc: dict) -> str:
    payload = {
        "sub": admin_doc.get("email"),
        "role": admin_doc.get("role", "admin"),
        "name": admin_doc.get("full_name", "Admin"),
        "admin_id": str(admin_doc.get("_id")),
        "force_password_change": admin_doc.get("force_password_change") is True,
    }
    return create_access_token(data=payload, expires_delta=timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES))


@router.get("/security", response_class=HTMLResponse, summary="Security and admins")
async def security_index(
    request: Request,
    status: str | None = None,
    error: str | None = None,
    admin: dict = Depends(require_admin),
):
    col = get_collection("admin_users")
    docs = await col.find({}).sort("email", 1).to_list(length=500)
    admins = [_admin_view(doc) for doc in docs]
    current_doc = await _current_admin_doc(admin)
    stats = {
        "total": len(admins),
        "active": sum(1 for item in admins if item["is_active"]),
        "super_admin": sum(1 for item in admins if item["role"] == "super_admin"),
        "inactive": sum(1 for item in admins if not item["is_active"]),
    }
    return templates.TemplateResponse(
        "admin/security/index.html",
        {
            "request": request,
            "admin": admin,
            "admins": admins,
            "current_admin": _admin_view(current_doc) if current_doc else None,
            "stats": stats,
            "is_super_admin": _is_super_admin(admin),
            "status": status,
            "error": error,
            "force_only": False,
            "title": "Security & Admins — Bro Dewata Admin",
        },
    )


@router.get("/security/change-password", response_class=HTMLResponse, summary="Change admin password")
async def security_change_password_page(
    request: Request,
    force: str | None = None,
    status: str | None = None,
    error: str | None = None,
    admin: dict = Depends(require_admin),
):
    current_doc = await _current_admin_doc(admin)
    return templates.TemplateResponse(
        "admin/security/index.html",
        {
            "request": request,
            "admin": admin,
            "admins": [],
            "current_admin": _admin_view(current_doc) if current_doc else None,
            "stats": {"total": 0, "active": 0, "super_admin": 0, "inactive": 0},
            "is_super_admin": _is_super_admin(admin),
            "status": status,
            "error": error,
            "force_only": force == "1" or admin.get("force_password_change") is True,
            "title": "Change Password — Bro Dewata Admin",
        },
    )


@router.post("/security/admins", summary="Create admin user")
async def create_admin_user(
    request: Request,
    full_name: str = Form(...),
    email: str = Form(...),
    role: str = Form("admin"),
    password: str = Form(...),
    confirm_password: str = Form(...),
    is_active: str = Form("true"),
    force_password_change: str | None = Form(None),
    admin: dict = Depends(require_admin),
):
    if not _is_super_admin(admin):
        return _redirect(error="permission")
    email_clean = _clean_email(email)
    name_clean = _clean_name(full_name)
    role_clean = role if role in VALID_ROLES else "admin"
    if not email_clean or not name_clean:
        return _redirect(error="missing_fields")
    if password != confirm_password:
        return _redirect(error="password_mismatch")
    if len(password) < 8:
        return _redirect(error="weak_password")
    col = get_collection("admin_users")
    if await col.find_one({"email": email_clean}):
        return _redirect(error="duplicate_email")
    now = _now()
    await col.insert_one({
        "email": email_clean,
        "hashed_password": hash_password(password),
        "full_name": name_clean,
        "role": role_clean,
        "is_active": _form_bool(is_active),
        "force_password_change": _form_bool(force_password_change),
        "created_by": admin.get("sub"),
        "created_at": now,
        "updated_at": now,
        "last_login_at": None,
    })
    return _redirect(status="admin_created")


@router.post("/security/admins/{admin_id}/update", summary="Update admin user")
async def update_admin_user(
    admin_id: str,
    request: Request,
    full_name: str = Form(...),
    role: str = Form("admin"),
    is_active: str | None = Form(None),
    force_password_change: str | None = Form(None),
    admin: dict = Depends(require_admin),
):
    if not _is_super_admin(admin):
        return _redirect(error="permission")
    oid = _object_id(admin_id)
    if not oid:
        return _redirect(error="not_found")
    col = get_collection("admin_users")
    target = await col.find_one({"_id": oid})
    if not target:
        return _redirect(error="not_found")
    name_clean = _clean_name(full_name)
    role_clean = role if role in VALID_ROLES else "admin"
    active_bool = _form_bool(is_active)
    force_bool = _form_bool(force_password_change)
    current_email = _clean_email(admin.get("sub") or "")
    target_email = _clean_email(target.get("email") or "")
    if not name_clean:
        return _redirect(error="missing_fields")
    if target_email == current_email and not active_bool:
        return _redirect(error="self_deactivate")
    target_is_active_super = target.get("role") == "super_admin" and target.get("is_active") is not False
    if target_is_active_super and (role_clean != "super_admin" or not active_bool):
        remaining = await _super_admin_count(exclude_id=oid, active_only=True)
        if remaining < 1:
            return _redirect(error="last_super_admin")
    await col.update_one({"_id": oid}, {"$set": {
        "full_name": name_clean,
        "role": role_clean,
        "is_active": active_bool,
        "force_password_change": force_bool,
        "updated_at": _now(),
        "updated_by": admin.get("sub"),
    }})
    return _redirect(status="admin_updated")


@router.post("/security/admins/{admin_id}/reset-password", summary="Reset admin password")
async def reset_admin_password(
    admin_id: str,
    request: Request,
    password: str = Form(...),
    confirm_password: str = Form(...),
    admin: dict = Depends(require_admin),
):
    if not _is_super_admin(admin):
        return _redirect(error="permission")
    oid = _object_id(admin_id)
    if not oid:
        return _redirect(error="not_found")
    col = get_collection("admin_users")
    target = await col.find_one({"_id": oid})
    if not target:
        return _redirect(error="not_found")
    if _clean_email(target.get("email") or "") == _clean_email(admin.get("sub") or ""):
        return _redirect(error="use_change_password")
    if password != confirm_password:
        return _redirect(error="password_mismatch")
    if len(password) < 8:
        return _redirect(error="weak_password")
    now = _now()
    await col.update_one({"_id": oid}, {"$set": {
        "hashed_password": hash_password(password),
        "force_password_change": True,
        "updated_at": now,
        "password_reset_at": now,
        "password_reset_by": admin.get("sub"),
    }})
    return _redirect(status="password_reset")


@router.post("/security/admins/{admin_id}/toggle-active", summary="Toggle admin active status")
async def toggle_admin_active(
    admin_id: str,
    request: Request,
    admin: dict = Depends(require_admin),
):
    if not _is_super_admin(admin):
        return _redirect(error="permission")
    oid = _object_id(admin_id)
    if not oid:
        return _redirect(error="not_found")
    col = get_collection("admin_users")
    target = await col.find_one({"_id": oid})
    if not target:
        return _redirect(error="not_found")
    current_email = _clean_email(admin.get("sub") or "")
    target_email = _clean_email(target.get("email") or "")
    target_active = target.get("is_active") is not False
    next_active = not target_active
    if target_email == current_email and not next_active:
        return _redirect(error="self_deactivate")
    if target_active and target.get("role") == "super_admin" and not next_active:
        remaining = await _super_admin_count(exclude_id=oid, active_only=True)
        if remaining < 1:
            return _redirect(error="last_super_admin")
    await col.update_one({"_id": oid}, {"$set": {
        "is_active": next_active,
        "updated_at": _now(),
        "updated_by": admin.get("sub"),
    }})
    return _redirect(status="status_updated")


@router.post("/security/change-password", summary="Change own admin password")
async def change_own_password(
    request: Request,
    current_password: str = Form(...),
    new_password: str = Form(...),
    confirm_password: str = Form(...),
    admin: dict = Depends(require_admin),
):
    current_doc = await _current_admin_doc(admin)
    target_url = CHANGE_PASSWORD_URL
    if not current_doc:
        return _redirect(error="not_found", target=target_url)
    if new_password != confirm_password:
        return _redirect(error="password_mismatch", target=target_url)
    if len(new_password) < 8:
        return _redirect(error="weak_password", target=target_url)
    if not verify_password(current_password, current_doc.get("hashed_password", "")):
        return _redirect(error="invalid_current_password", target=target_url)
    if verify_password(new_password, current_doc.get("hashed_password", "")):
        return _redirect(error="same_password", target=target_url)
    col = get_collection("admin_users")
    now = _now()
    await col.update_one({"_id": current_doc["_id"]}, {"$set": {
        "hashed_password": hash_password(new_password),
        "force_password_change": False,
        "updated_at": now,
        "password_changed_at": now,
    }})
    updated_doc = await col.find_one({"_id": current_doc["_id"]}) or current_doc
    updated_doc["force_password_change"] = False
    response = _redirect(status="password_changed")
    response.set_cookie(
        key=COOKIE_NAME,
        value=_make_admin_token(updated_doc),
        httponly=True,
        samesite="lax",
        secure=False,
        max_age=COOKIE_MAX_AGE,
    )
    return response
