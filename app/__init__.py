# app package
from __future__ import annotations

from datetime import datetime
import html
import json
import re
from urllib.parse import quote

import fastapi
import fastapi.templating
from starlette.responses import HTMLResponse, Response


# ---------------------------------------------------------------------------
# Jinja filters and globals
# ---------------------------------------------------------------------------

_original_jinja_init = fastapi.templating.Jinja2Templates.__init__


def _format_rupiah(value):
    if value is None or value == "":
        return "-"
    try:
        val = float(value)
        formatted = f"{val:,.0f}".replace(",", ".")
        return f"Rp {formatted}"
    except (ValueError, TypeError):
        return str(value)


def _format_currency(value, currency="IDR"):
    if value is None or value == "":
        return "-"
    try:
        val = float(value)
        if str(currency).strip().upper() == "IDR":
            formatted = f"{val:,.0f}".replace(",", ".")
            return f"Rp {formatted}"
        formatted = f"{val:,.0f}"
        return f"{currency} {formatted}"
    except (ValueError, TypeError):
        return str(value)


def _get_customer_user_for_template(request):
    try:
        from app.core.user_session import get_optional_customer_user

        return get_optional_customer_user(request)
    except Exception:
        return None


def _custom_jinja_init(self, *args, **kwargs):
    _original_jinja_init(self, *args, **kwargs)
    from app.services.geo_currency_service import convert_price, format_converted_price
    self.env.filters["format_rupiah"] = _format_rupiah
    self.env.filters["format_currency"] = _format_currency
    self.env.filters["convert_price"] = convert_price
    self.env.filters["format_converted_price"] = format_converted_price
    self.env.globals["get_customer_user"] = _get_customer_user_for_template


fastapi.templating.Jinja2Templates.__init__ = _custom_jinja_init


# ---------------------------------------------------------------------------
# Public customer auth bootstrap + auth-aware public navbar
# ---------------------------------------------------------------------------

_ORIGINAL_FASTAPI_INIT = fastapi.FastAPI.__init__
_HEADER_PATTERNS = (
    re.compile(
        r"\s*<header\s+class=\"[^\"]*(?:\bsite-header\b|\bhn-header\b|\bheader\b)[^\"]*\"[^>]*>.*?</header>",
        re.DOTALL,
    ),
)


def _current_public_next_url(request) -> str:
    next_url = request.url.path or "/"
    if request.url.query:
        next_url = f"{next_url}?{request.url.query}"
    return quote(next_url, safe="")


def _active_nav(path: str) -> str:
    if path == "/":
        return "home"
    if path.startswith("/transportation"):
        return "transportation"
    if path.startswith("/packages"):
        return "packages"
    return ""


def _nav_link_class(key: str, active: str) -> str:
    return "bd-nav-link active" if key == active else "bd-nav-link"


def _should_rewrite_public_nav(request, content_type: str) -> bool:
    path = request.url.path or "/"
    if "text/html" not in (content_type or "").lower():
        return False
    if path.startswith(("/admin", "/api", "/static", "/auth")):
        return False
    if path in {"/login", "/register", "/forgot-password", "/logout", "/health"}:
        return False
    return True


def _read_customer_user(request) -> dict | None:
    try:
        from app.core.user_session import get_optional_customer_user

        return get_optional_customer_user(request)
    except Exception:
        return None


def _display_name(customer_user: dict | None) -> str:
    if not customer_user:
        return ""
    name = customer_user.get("name") or customer_user.get("email") or "Account"
    return str(name).strip() or "Account"


def _initials(name: str) -> str:
    parts = [part for part in name.replace("@", " ").replace(".", " ").split() if part]
    if not parts:
        return "BD"
    return "".join(part[0] for part in parts[:2]).upper()


def _safe_json_for_script(payload: dict) -> str:
    return (
        json.dumps(payload, ensure_ascii=False)
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )


def _build_public_nav(request, customer_user: dict | None) -> str:
    path = request.url.path or "/"
    active = _active_nav(path)
    next_param = _current_public_next_url(request)
    raw_name = _display_name(customer_user)
    name = html.escape(raw_name)
    initials = html.escape(_initials(raw_name))
    email = str((customer_user or {}).get("email") or "")

    auth_state_json = _safe_json_for_script(
        {
            "isAuthenticated": bool(customer_user),
            "name": raw_name if customer_user else "",
            "email": email if customer_user else "",
            "profileUrl": "/account/profile",
            "loginUrl": f"/login?next={next_param}",
        }
    )

    home_class = _nav_link_class("home", active)
    transportation_class = _nav_link_class("transportation", active)
    packages_class = _nav_link_class("packages", active)

    # Active bottom nav calculation
    is_home_active = path == "/"
    is_booking_active = path.startswith(("/account/bookings", "/transportation", "/packages", "/airport-transfer", "/rental", "/payment"))
    is_account_active = (path.startswith(("/account", "/login", "/register")) and not path.startswith("/account/bookings"))

    b_home_class = "bd-bottom-nav-item active" if is_home_active else "bd-bottom-nav-item"
    b_booking_class = "bd-bottom-nav-item active" if (is_booking_active and not is_home_active) else "bd-bottom-nav-item"
    b_account_class = "bd-bottom-nav-item active" if is_account_active else "bd-bottom-nav-item"

    booking_url = "/account/bookings" if customer_user else "/transportation"
    account_url = "/account/profile" if customer_user else f"/login?next={next_param}"

    currency_select_desktop = """
        <select class="currency-switcher-select" style="font-family:'Inter',system-ui,-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif!important;font-size:13px!important;font-weight:700!important;color:#111827!important;background:#ffffff url(&quot;data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' fill='none' viewBox='0 0 24 24' stroke='%23006e2e' stroke-width='2.5'%3E%3Cpath stroke-linecap='round' stroke-linejoin='round' d='M19 9l-7 7-7-7'%3E%3C/path%3E%3C/svg%3E&quot;) no-repeat right 12px center / 12px 12px !important;border:1.5px solid #00b14f!important;border-radius:999px!important;padding:0 32px 0 14px!important;cursor:pointer!important;outline:none!important;display:inline-block!important;height:36px!important;line-height:34px!important;box-shadow:0 2px 4px rgba(0,0,0,0.08)!important;-webkit-appearance:none!important;-moz-appearance:none!important;appearance:none!important;">
          <option value="IDR">IDR</option>
          <option value="USD">USD</option>
          <option value="AUD">AUD</option>
          <option value="SGD">SGD</option>
          <option value="EUR">EUR</option>
          <option value="GBP">GBP</option>
          <option value="JPY">JPY</option>
          <option value="MYR">MYR</option>
        </select>
    """
    currency_btn_mobile = """
        <button type="button" class="bd-mobile-currency-btn" data-open-sheet="bd-currency-sheet" aria-label="Select currency">
          <span class="bd-curr-pill-text">USD</span>
          <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="#006e2e" stroke-width="2.5"><path stroke-linecap="round" stroke-linejoin="round" d="M19 9l-7 7-7-7"/></svg>
        </button>
    """

    if customer_user:
        desktop_actions = f"""
        <div class="bd-nav-user">
          {currency_select_desktop}
          <a class="bd-nav-link" href="/account/bookings">My Bookings</a>
          <details class="bd-nav-account">
            <summary aria-label="Open account menu"><span class="bd-nav-avatar">{initials}</span><span class="bd-nav-name">{name}</span></summary>
            <div class="bd-nav-dropdown">
              <a href="/account/profile">Profile</a>
              <a href="/account/bookings">My Bookings</a>
              <a href="/logout">Logout</a>
            </div>
          </details>
        </div>
        """
        mobile_top_actions = f"""
        <div class="bd-mobile-top-actions">
          {currency_btn_mobile}
          <button type="button" class="bd-mobile-avatar-btn" data-open-sheet="bd-account-sheet" aria-label="User profile"><span class="bd-nav-avatar">{initials}</span></button>
          <button id="mobile-toggle" class="bd-mobile-toggle" aria-label="Open menu"><span class="material-symbols-outlined">menu</span></button>
        </div>
        """
        mobile_actions = f"""
        <div class="bd-mobile-account-chip"><span class="bd-nav-avatar">{initials}</span><span>{name}</span></div>
        <a class="bd-nav-link" href="/account/profile">Profile</a>
        <a class="bd-nav-link" href="/account/bookings">My Bookings</a>
        <a class="bd-nav-btn bd-nav-btn-secondary" href="/logout">Logout</a>
        """
        sheet_user_card = f"""
        <div class="bd-sheet-user-card logged-in">
          <div class="bd-sheet-user-head">
            <span class="bd-nav-avatar lg">{initials}</span>
            <div class="bd-sheet-user-meta">
              <strong>{name}</strong>
              <span>{email or 'Customer Account'}</span>
            </div>
          </div>
          <div class="bd-sheet-user-actions">
            <a href="/account/profile" class="bd-sheet-btn secondary">Edit Profile</a>
            <a href="/logout" class="bd-sheet-btn danger">Logout</a>
          </div>
        </div>
        """
    else:
        desktop_actions = f"""
        <div class="bd-nav-auth-actions">
          {currency_select_desktop}
          <a class="bd-nav-btn bd-nav-btn-secondary" href="/login?next={next_param}">Login</a>
          <a class="bd-nav-btn bd-nav-btn-primary" href="/register?next={next_param}">Sign Up</a>
        </div>
        """
        mobile_top_actions = f"""
        <div class="bd-mobile-top-actions">
          {currency_btn_mobile}
          <button type="button" class="bd-mobile-login-icon" data-open-sheet="bd-account-sheet" aria-label="Login / Account"><span class="material-symbols-outlined">account_circle</span></button>
          <button id="mobile-toggle" class="bd-mobile-toggle" aria-label="Open menu"><span class="material-symbols-outlined">menu</span></button>
        </div>
        """
        mobile_actions = f"""
        <a class="bd-nav-btn bd-nav-btn-secondary" href="/login?next={next_param}">Login</a>
        <a class="bd-nav-btn bd-nav-btn-primary" href="/register?next={next_param}">Sign Up</a>
        """
        sheet_user_card = f"""
        <div class="bd-sheet-user-card guest">
          <div class="bd-sheet-guest-text">
            <strong>Welcome to Bro Dewata</strong>
            <p>Sign in for instant booking status and faster checkout.</p>
          </div>
          <div class="bd-sheet-guest-actions">
            <a href="/login?next={next_param}" class="bd-sheet-btn primary">Log In</a>
            <a href="/register?next={next_param}" class="bd-sheet-btn secondary">Sign Up</a>
          </div>
        </div>
        """

    return f"""
  <style id="bd-auth-aware-navbar-style">
    .site-header.bd-public-header {{ position: sticky; top: 0; z-index: 50; background: rgba(248,249,250,.92); backdrop-filter: blur(14px); -webkit-backdrop-filter: blur(14px); border-bottom: 1px solid rgba(229,231,235,.9); }}
    .bd-nav-container {{ width: min(1180px, calc(100% - 40px)); margin: 0 auto; }} .bd-nav-inner {{ height: 76px; display: flex; align-items: center; justify-content: space-between; gap: 24px; }} .bd-brand {{ display: flex; align-items: center; color: var(--green-dark, #006e2e); text-decoration: none; }} .bd-brand-logo {{ height: 50px; width: auto; max-width: 178px; display: block; object-fit: contain; }}
    .bd-desktop-nav {{ display: flex; align-items: center; gap: 30px; }} .bd-nav-link {{ position: relative; font-size: 14px; font-weight: 600; color: #3d4a3d; text-decoration: none; }} .bd-nav-link:hover, .bd-nav-link.active {{ color: var(--green-dark, #006e2e); }} .bd-desktop-nav .bd-nav-link.active::after {{ content: ""; position: absolute; left: 0; right: 0; bottom: -12px; height: 2px; border-radius: 999px; background: var(--green, #00b14f); }}
    .bd-nav-btn {{ display: inline-flex; min-height: 46px; align-items: center; justify-content: center; gap: 8px; border-radius: 999px; padding: 0 22px; font-size: 12px; font-weight: 800; letter-spacing: .08em; text-transform: uppercase; text-decoration: none; transition: .2s; }} .bd-nav-btn:hover {{ transform: translateY(-1px); }} .bd-nav-btn-primary {{ background: var(--green, #00b14f); color: #fff; border: 1px solid var(--green, #00b14f); }} .bd-nav-btn-primary:hover {{ background: var(--green-dark, #006e2e); border-color: var(--green-dark, #006e2e); }} .bd-nav-btn-secondary {{ background: var(--card, #fff); color: var(--text, #111827); border: 1px solid var(--border, #e5e7eb); }} .bd-nav-btn-secondary:hover {{ color: var(--green-dark, #006e2e); border-color: var(--green, #00b14f); }}
    .bd-nav-auth-actions, .bd-nav-user {{ display: flex; align-items: center; gap: 12px; }} .bd-nav-account {{ position: relative; }} .bd-nav-account summary {{ list-style: none; display: inline-flex; min-height: 46px; align-items: center; gap: 10px; cursor: pointer; border: 1px solid var(--border, #e5e7eb); border-radius: 999px; background: #fff; padding: 4px 14px 4px 5px; color: var(--text, #111827); font-weight: 800; }} .bd-nav-account summary::-webkit-details-marker {{ display: none; }} .bd-nav-avatar {{ width: 36px; height: 36px; display: inline-grid; place-items: center; border-radius: 999px; background: var(--green-soft, #e6f7ed); color: var(--green-dark, #006e2e); font-size: 12px; font-weight: 900; flex: 0 0 auto; }} .bd-nav-avatar.lg {{ width: 48px; height: 48px; font-size: 16px; }} .bd-nav-name {{ max-width: 132px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 13px; }} .bd-nav-dropdown {{ position: absolute; right: 0; top: calc(100% + 10px); min-width: 190px; display: grid; gap: 4px; padding: 10px; border: 1px solid var(--border, #e5e7eb); border-radius: 18px; background: #fff; box-shadow: 0 18px 42px rgba(17,24,39,.14); }} .bd-nav-dropdown a {{ padding: 10px 12px; border-radius: 12px; color: #374151; font-size: 14px; font-weight: 700; text-decoration: none; }} .bd-nav-dropdown a:hover {{ background: var(--green-soft, #e6f7ed); color: var(--green-dark, #006e2e); }}
    .currency-switcher-select {{ font-family: 'Inter', system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif !important; font-size: 13px !important; font-weight: 700 !important; color: #111827 !important; -webkit-appearance: none !important; -moz-appearance: none !important; appearance: none !important; background-color: #ffffff !important; background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' fill='none' viewBox='0 0 24 24' stroke='%23006e2e' stroke-width='2.5'%3E%3Cpath stroke-linecap='round' stroke-linejoin='round' d='M19 9l-7 7-7-7'%3E%3C/path%3E%3C/svg%3E") !important; background-repeat: no-repeat !important; background-position: right 12px center !important; background-size: 12px 12px !important; border: 1.5px solid #00b14f !important; border-radius: 999px !important; padding: 0 32px 0 14px !important; cursor: pointer !important; outline: none !important; display: inline-block !important; height: 36px !important; line-height: 34px !important; box-shadow: 0 2px 4px rgba(0,0,0,0.08) !important; vertical-align: middle !important; box-sizing: border-box !important; transition: border-color .2s, box-shadow .2s !important; }}
    .currency-switcher-select:hover {{ border-color: #006e2e !important; }}
    .currency-switcher-select:focus {{ border-color: #006e2e !important; box-shadow: 0 0 0 3px rgba(0,177,79,.18) !important; }}
    .bd-mobile-top-actions {{ display: none; align-items: center; gap: 8px; }}
    .bd-mobile-currency-btn {{ display: inline-flex; align-items: center; gap: 6px; height: 34px; padding: 0 12px; border-radius: 999px; border: 1.5px solid #00b14f; background: #ffffff; color: #111827; font-family: 'Inter', system-ui, sans-serif; font-size: 13px; font-weight: 700; cursor: pointer; box-shadow: 0 2px 4px rgba(0,0,0,0.06); }}
    .bd-mobile-currency-btn:active {{ transform: scale(0.96); }}
    .bd-mobile-avatar-btn {{ background: none; border: none; padding: 0; cursor: pointer; display: flex; align-items: center; }}
    .bd-mobile-login-icon {{ width: 36px; height: 36px; display: grid; place-items: center; color: var(--green-dark, #006e2e); text-decoration: none; border: none; background: none; cursor: pointer; padding: 0; }}
    .bd-mobile-toggle {{ display: none; width: 36px; height: 36px; border: 1px solid var(--border, #e5e7eb); border-radius: 999px; background: var(--card, #fff); color: var(--green-dark, #006e2e); place-items: center; padding: 0; }} .bd-mobile-nav {{ display: none; padding: 0 0 18px; gap: 14px; }} .bd-mobile-nav.open {{ display: grid; }} .bd-mobile-account-chip {{ display: flex; align-items: center; gap: 10px; padding: 10px 12px; border: 1px solid var(--border, #e5e7eb); border-radius: 16px; background: #fff; font-weight: 800; color: var(--text, #111827); }}
    
    /* Bottom Navigation Bar (Mobile App Style) */
    .bd-mobile-bottom-nav {{ display: none; position: fixed; bottom: 0; left: 0; right: 0; z-index: 990; background: rgba(255,255,255,0.96); backdrop-filter: blur(16px); -webkit-backdrop-filter: blur(16px); border-top: 1px solid rgba(229,231,235,0.85); box-shadow: 0 -4px 20px rgba(0,0,0,0.06); padding: 6px 16px calc(6px + env(safe-area-inset-bottom, 0px)); }}
    .bd-mobile-bottom-nav-inner {{ max-width: 480px; margin: 0 auto; display: flex; align-items: center; justify-content: space-around; }}
    .bd-bottom-nav-item {{ display: flex; flex-direction: column; align-items: center; justify-content: center; text-decoration: none; min-width: 70px; padding: 4px 8px; border-radius: 16px; transition: transform .15s ease, color .15s ease; color: #6b7280; cursor: pointer; background: none; border: none; }}
    .bd-bottom-nav-item:active {{ transform: scale(0.92); }}
    .bd-bottom-nav-icon {{ width: 44px; height: 28px; border-radius: 999px; display: grid; place-items: center; transition: background .2s ease, color .2s ease; }}
    .bd-bottom-nav-icon .material-symbols-outlined {{ font-size: 22px; }}
    .bd-bottom-nav-label {{ font-family: 'Inter', system-ui, sans-serif; font-size: 11px; font-weight: 600; margin-top: 2px; }}
    .bd-bottom-nav-item.active {{ color: #006e2e; }}
    .bd-bottom-nav-item.active .bd-bottom-nav-icon {{ background: #e6f7ed; color: #006e2e; }}
    .bd-bottom-nav-item.active .bd-bottom-nav-icon .material-symbols-outlined {{ font-variation-settings: 'FILL' 1; }}
    .bd-bottom-nav-item.active .bd-bottom-nav-label {{ font-weight: 800; color: #006e2e; }}

    /* Interactive Bottom Sheets Styles */
    body.bd-sheet-open {{ overflow: hidden !important; }}
    .bd-bottom-sheet {{ position: fixed; inset: 0; z-index: 1000; visibility: hidden; pointer-events: none; transition: visibility .3s ease; }}
    .bd-bottom-sheet.open {{ visibility: visible; pointer-events: auto; }}
    .bd-sheet-backdrop {{ position: absolute; inset: 0; background: rgba(17, 24, 39, 0.55); backdrop-filter: blur(6px); -webkit-backdrop-filter: blur(6px); opacity: 0; transition: opacity .3s ease; }}
    .bd-bottom-sheet.open .bd-sheet-backdrop {{ opacity: 1; }}
    .bd-sheet-content {{ position: absolute; bottom: 0; left: 0; right: 0; max-height: 90vh; background: #ffffff; border-radius: 28px 28px 0 0; box-shadow: 0 -10px 40px rgba(0,0,0,0.2); transform: translateY(100%); transition: transform .32s cubic-bezier(0.32, 0.72, 0, 1); display: flex; flex-direction: column; overflow: hidden; padding-bottom: max(16px, env(safe-area-inset-bottom, 0px)); }}
    .bd-bottom-sheet.open .bd-sheet-content {{ transform: translateY(0); }}
    .bd-sheet-handle {{ width: 40px; height: 5px; border-radius: 999px; background: #d1d5db; margin: 12px auto 6px; flex: 0 0 auto; cursor: grab; }}
    .bd-sheet-header {{ display: flex; align-items: flex-start; justify-content: space-between; padding: 12px 20px 16px; border-bottom: 1px solid #f3f4f6; }}
    .bd-sheet-title {{ font-family: 'Plus Jakarta Sans', 'Inter', sans-serif; font-size: 18px; font-weight: 800; color: #111827; margin: 0; }}
    .bd-sheet-subtitle {{ font-size: 13px; color: #6b7280; margin: 2px 0 0; }}
    .bd-sheet-close-btn {{ width: 34px; height: 34px; border-radius: 999px; background: #f3f4f6; border: none; color: #4b5563; display: grid; place-items: center; cursor: pointer; }}
    .bd-sheet-close-btn:active {{ background: #e5e7eb; }}
    .bd-sheet-body {{ padding: 16px 20px; overflow-y: auto; overscroll-behavior: contain; display: flex; flex-direction: column; gap: 14px; max-height: 75vh; }}
    
    /* Currency Grid */
    .bd-currency-grid {{ display: grid; grid-template-columns: repeat(2, 1fr); gap: 10px; }}
    .bd-currency-option {{ display: flex; align-items: center; justify-content: space-between; padding: 12px 14px; border: 1.5px solid #e5e7eb; border-radius: 16px; background: #ffffff; cursor: pointer; text-align: left; transition: all .15s ease; }}
    .bd-currency-option:active {{ transform: scale(0.98); }}
    .bd-currency-option.active {{ border-color: #00b14f; background: #e6f7ed; }}
    .bd-curr-item-left {{ display: flex; align-items: center; gap: 10px; }}
    .bd-curr-flag {{ font-size: 20px; }}
    .bd-curr-info {{ display: flex; flex-direction: column; }}
    .bd-curr-info strong {{ font-size: 14px; font-weight: 800; color: #111827; }}
    .bd-curr-info span {{ font-size: 11px; color: #6b7280; }}
    .bd-curr-check {{ font-size: 20px; color: #006e2e; display: none; }}
    .bd-currency-option.active .bd-curr-check {{ display: inline-block; }}
    .bd-currency-option.active strong {{ color: #006e2e; }}

    /* User State Card & Menu in Sheet */
    .bd-sheet-user-card {{ border: 1px solid #e5e7eb; border-radius: 20px; padding: 16px; background: #f9fafb; }}
    .bd-sheet-user-head {{ display: flex; align-items: center; gap: 12px; margin-bottom: 12px; }}
    .bd-sheet-user-meta {{ display: flex; flex-direction: column; overflow: hidden; }}
    .bd-sheet-user-meta strong {{ font-size: 15px; font-weight: 800; color: #111827; text-overflow: ellipsis; white-space: nowrap; overflow: hidden; }}
    .bd-sheet-user-meta span {{ font-size: 12px; color: #6b7280; text-overflow: ellipsis; white-space: nowrap; overflow: hidden; }}
    .bd-sheet-user-actions, .bd-sheet-guest-actions {{ display: flex; gap: 10px; }}
    .bd-sheet-btn {{ flex: 1; min-height: 40px; display: inline-flex; align-items: center; justify-content: center; border-radius: 999px; font-size: 13px; font-weight: 700; text-decoration: none; text-align: center; border: 1px solid transparent; }}
    .bd-sheet-btn.primary {{ background: #00b14f; color: #fff; }}
    .bd-sheet-btn.secondary {{ background: #fff; border-color: #d1d5db; color: #374151; }}
    .bd-sheet-btn.danger {{ background: #fff; border-color: #fecaca; color: #dc2626; }}
    .bd-sheet-guest-text strong {{ font-size: 15px; font-weight: 800; color: #111827; display: block; margin-bottom: 4px; }}
    .bd-sheet-guest-text p {{ font-size: 13px; color: #6b7280; margin: 0 0 12px; }}

    .bd-sheet-menu {{ display: flex; flex-direction: column; gap: 6px; }}
    .bd-sheet-menu-item {{ display: flex; align-items: center; gap: 12px; padding: 12px 14px; border-radius: 16px; text-decoration: none; color: #1f2937; background: #ffffff; border: 1px solid #f3f4f6; transition: background .15s ease; }}
    .bd-sheet-menu-item:active {{ background: #f9fafb; }}
    .bd-sheet-menu-icon {{ width: 36px; height: 36px; border-radius: 12px; background: #f3f4f6; display: grid; place-items: center; color: #006e2e; flex: 0 0 auto; }}
    .bd-sheet-menu-icon.bd-icon-whatsapp {{ background: #e6f7ed; color: #006e2e; }}
    .bd-sheet-menu-text {{ flex: 1; display: flex; flex-direction: column; }}
    .bd-sheet-menu-text strong {{ font-size: 14px; font-weight: 700; color: #111827; }}
    .bd-sheet-menu-text span {{ font-size: 11px; color: #6b7280; }}
    .bd-badge-online {{ font-size: 10px; font-weight: 800; background: #dcfce7; color: #166534; padding: 2px 6px; border-radius: 999px; text-transform: uppercase; }}
    .bd-sheet-menu-arrow {{ color: #9ca3af; font-size: 20px; }}
    .bd-sheet-footer {{ text-align: center; padding: 10px 0; color: #9ca3af; font-size: 11px; }}

    /* PWA Install Banner & iOS Modal */
    .bd-pwa-install-banner {{ position: fixed; top: 12px; left: 16px; right: 16px; max-width: 480px; margin: 0 auto; z-index: 995; background: #ffffff; border: 1px solid #e5e7eb; border-radius: 20px; box-shadow: 0 10px 30px rgba(0,0,0,0.12); padding: 12px 16px; display: none; transform: translateY(-120%); transition: transform .35s cubic-bezier(0.32, 0.72, 0, 1); }}
    .bd-pwa-install-banner.show {{ display: block; transform: translateY(0); }}
    .bd-pwa-banner-inner {{ display: flex; align-items: center; justify-content: space-between; gap: 12px; }}
    .bd-pwa-banner-icon {{ width: 42px; height: 42px; border-radius: 12px; overflow: hidden; background: #e6f7ed; display: grid; place-items: center; flex: 0 0 auto; }}
    .bd-pwa-banner-icon img {{ width: 32px; height: 32px; object-fit: contain; }}
    .bd-pwa-banner-text {{ flex: 1; display: flex; flex-direction: column; }}
    .bd-pwa-banner-text strong {{ font-size: 13px; font-weight: 800; color: #111827; }}
    .bd-pwa-banner-text span {{ font-size: 11px; color: #6b7280; }}
    .bd-pwa-banner-actions {{ display: flex; align-items: center; gap: 8px; }}
    .bd-pwa-btn-dismiss {{ background: none; border: none; font-size: 12px; font-weight: 700; color: #6b7280; padding: 6px 8px; cursor: pointer; }}
    .bd-pwa-btn-install {{ background: #006e2e; color: #ffffff; border: none; border-radius: 999px; font-size: 12px; font-weight: 800; padding: 6px 14px; cursor: pointer; }}
    
    .bd-ios-step {{ display: flex; align-items: flex-start; gap: 12px; padding: 12px; background: #f9fafb; border-radius: 16px; border: 1px solid #f3f4f6; }}
    .bd-ios-step-num {{ width: 26px; height: 26px; border-radius: 999px; background: #006e2e; color: #fff; font-size: 12px; font-weight: 800; display: grid; place-items: center; flex: 0 0 auto; }}
    .bd-ios-step-text {{ font-size: 13px; color: #374151; line-height: 1.45; }}

    @media (max-width: 980px) {{
      body {{ padding-bottom: calc(64px + env(safe-area-inset-bottom, 0px)) !important; }}
      .bd-desktop-nav, .bd-nav-auth-actions, .bd-nav-user {{ display: none; }}
      .bd-mobile-top-actions {{ display: flex; }}
      .bd-mobile-toggle {{ display: inline-grid; }}
      .bd-mobile-bottom-nav {{ display: block; }}
    }}
    @media (max-width: 640px) {{
      .bd-nav-container {{ width: min(100% - 24px, 1180px); }}
      .bd-nav-inner {{ height: 60px; }}
      .bd-brand-logo {{ height: 40px; }}
      .bd-mobile-nav .bd-nav-btn {{ width: 100%; }}
      .bd-currency-grid {{ grid-template-columns: 1fr; }}
    }}
  </style>
  <header class="site-header bd-public-header"><div class="bd-nav-container bd-nav-inner"><a class="bd-brand" href="/" aria-label="Bro Dewata home"><img class="bd-brand-logo" src="/static/uploads/logos/LOGO%20VERTIKAL.webp" alt="Bro Dewata"></a><nav class="bd-desktop-nav" aria-label="Main navigation"><a class="{home_class}" href="/">Home</a><a class="{transportation_class}" href="/transportation">Transportation</a><a class="{packages_class}" href="/packages">Packages</a></nav>{desktop_actions}{mobile_top_actions}</div><nav id="mobile-menu" class="bd-nav-container bd-mobile-nav" aria-label="Mobile navigation"><a class="{home_class}" href="/">Home</a><a class="{transportation_class}" href="/transportation">Transportation</a><a class="{packages_class}" href="/packages">Packages</a>{mobile_actions}</nav></header>
  
  <nav class="bd-mobile-bottom-nav" aria-label="Mobile App Navigation"><div class="bd-mobile-bottom-nav-inner"><a class="{b_home_class}" href="/" aria-label="Home"><div class="bd-bottom-nav-icon"><span class="material-symbols-outlined">home</span></div><span class="bd-bottom-nav-label">Home</span></a><a class="{b_booking_class}" href="{booking_url}" aria-label="Booking"><div class="bd-bottom-nav-icon"><span class="material-symbols-outlined">confirmation_number</span></div><span class="bd-bottom-nav-label">Booking</span></a><button type="button" class="{b_account_class}" data-open-sheet="bd-account-sheet" aria-label="Account"><div class="bd-bottom-nav-icon"><span class="material-symbols-outlined">person</span></div><span class="bd-bottom-nav-label">Account</span></button></div></nav>
  
  <!-- PWA Install Banner -->
  <div id="bd-pwa-banner" class="bd-pwa-install-banner">
    <div class="bd-pwa-banner-inner">
      <div class="bd-pwa-banner-icon">
        <img src="/static/uploads/logos/logo_favicon.webp" alt="Bro Dewata App">
      </div>
      <div class="bd-pwa-banner-text">
        <strong>Install Bro Dewata App</strong>
        <span>Fast booking & offline Bali access</span>
      </div>
      <div class="bd-pwa-banner-actions">
        <button type="button" class="bd-pwa-btn-dismiss" onclick="dismissPWABanner()">Later</button>
        <button type="button" class="bd-pwa-btn-install" onclick="triggerPWAInstall()">Install</button>
      </div>
    </div>
  </div>

  <!-- Interactive Currency Picker Bottom Sheet -->
  <div id="bd-currency-sheet" class="bd-bottom-sheet" aria-hidden="true" role="dialog" aria-label="Select Currency">
    <div class="bd-sheet-backdrop" data-close-sheet="bd-currency-sheet"></div>
    <div class="bd-sheet-content">
      <div class="bd-sheet-handle"></div>
      <div class="bd-sheet-header">
        <div>
          <h3 class="bd-sheet-title">Select Currency</h3>
          <p class="bd-sheet-subtitle">Prices will be converted automatically</p>
        </div>
        <button type="button" class="bd-sheet-close-btn" data-close-sheet="bd-currency-sheet" aria-label="Close currency picker"><span class="material-symbols-outlined">close</span></button>
      </div>
      <div class="bd-sheet-body">
        <div class="bd-currency-grid">
          <button type="button" class="bd-currency-option" data-currency="IDR"><div class="bd-curr-item-left"><span class="bd-curr-flag">🇮🇩</span><div class="bd-curr-info"><strong>IDR</strong><span>Indonesian Rupiah</span></div></div><span class="material-symbols-outlined bd-curr-check">check_circle</span></button>
          <button type="button" class="bd-currency-option" data-currency="USD"><div class="bd-curr-item-left"><span class="bd-curr-flag">🇺🇸</span><div class="bd-curr-info"><strong>USD</strong><span>US Dollar</span></div></div><span class="material-symbols-outlined bd-curr-check">check_circle</span></button>
          <button type="button" class="bd-currency-option" data-currency="AUD"><div class="bd-curr-item-left"><span class="bd-curr-flag">🇦🇺</span><div class="bd-curr-info"><strong>AUD</strong><span>Australian Dollar</span></div></div><span class="material-symbols-outlined bd-curr-check">check_circle</span></button>
          <button type="button" class="bd-currency-option" data-currency="SGD"><div class="bd-curr-item-left"><span class="bd-curr-flag">🇸🇬</span><div class="bd-curr-info"><strong>SGD</strong><span>Singapore Dollar</span></div></div><span class="material-symbols-outlined bd-curr-check">check_circle</span></button>
          <button type="button" class="bd-currency-option" data-currency="EUR"><div class="bd-curr-item-left"><span class="bd-curr-flag">🇪🇺</span><div class="bd-curr-info"><strong>EUR</strong><span>Euro</span></div></div><span class="material-symbols-outlined bd-curr-check">check_circle</span></button>
          <button type="button" class="bd-currency-option" data-currency="GBP"><div class="bd-curr-item-left"><span class="bd-curr-flag">🇬🇧</span><div class="bd-curr-info"><strong>GBP</strong><span>British Pound</span></div></div><span class="material-symbols-outlined bd-curr-check">check_circle</span></button>
          <button type="button" class="bd-currency-option" data-currency="JPY"><div class="bd-curr-item-left"><span class="bd-curr-flag">🇯🇵</span><div class="bd-curr-info"><strong>JPY</strong><span>Japanese Yen</span></div></div><span class="material-symbols-outlined bd-curr-check">check_circle</span></button>
          <button type="button" class="bd-currency-option" data-currency="MYR"><div class="bd-curr-item-left"><span class="bd-curr-flag">🇲🇾</span><div class="bd-curr-info"><strong>MYR</strong><span>Malaysian Ringgit</span></div></div><span class="material-symbols-outlined bd-curr-check">check_circle</span></button>
        </div>
      </div>
    </div>
  </div>

  <!-- Interactive Account & Support Bottom Sheet -->
  <div id="bd-account-sheet" class="bd-bottom-sheet" aria-hidden="true" role="dialog" aria-label="Account and Support">
    <div class="bd-sheet-backdrop" data-close-sheet="bd-account-sheet"></div>
    <div class="bd-sheet-content">
      <div class="bd-sheet-handle"></div>
      <div class="bd-sheet-header">
        <div>
          <h3 class="bd-sheet-title">Account & Support</h3>
        </div>
        <button type="button" class="bd-sheet-close-btn" data-close-sheet="bd-account-sheet" aria-label="Close account menu"><span class="material-symbols-outlined">close</span></button>
      </div>
      <div class="bd-sheet-body">
        {sheet_user_card}
        <div class="bd-sheet-menu">
          <a href="/account/bookings" class="bd-sheet-menu-item">
            <div class="bd-sheet-menu-icon"><span class="material-symbols-outlined">confirmation_number</span></div>
            <div class="bd-sheet-menu-text"><strong>Check Booking by Code</strong><span>View active itinerary status</span></div>
            <span class="material-symbols-outlined bd-sheet-menu-arrow">chevron_right</span>
          </a>
          <a href="/account/bookings" class="bd-sheet-menu-item">
            <div class="bd-sheet-menu-icon"><span class="material-symbols-outlined">history</span></div>
            <div class="bd-sheet-menu-text"><strong>My Bookings & History</strong><span>Access confirmed bookings</span></div>
            <span class="material-symbols-outlined bd-sheet-menu-arrow">chevron_right</span>
          </a>
          <a href="https://wa.me/6281234567890" target="_blank" rel="noopener noreferrer" class="bd-sheet-menu-item">
            <div class="bd-sheet-menu-icon bd-icon-whatsapp"><span class="material-symbols-outlined">chat</span></div>
            <div class="bd-sheet-menu-text">
              <div style="display:flex;align-items:center;gap:6px;"><strong>24/7 WhatsApp Concierge</strong><span class="bd-badge-online">Online</span></div>
              <span>Direct chat with local Bali support team</span>
            </div>
            <span class="material-symbols-outlined bd-sheet-menu-arrow">chevron_right</span>
          </a>
          <a href="/#contact" class="bd-sheet-menu-item">
            <div class="bd-sheet-menu-icon"><span class="material-symbols-outlined">help_outline</span></div>
            <div class="bd-sheet-menu-text"><strong>FAQs & Travel Guide</strong><span>Tips on airport pickups & tours</span></div>
            <span class="material-symbols-outlined bd-sheet-menu-arrow">chevron_right</span>
          </a>
          <a href="/terms-and-conditions" class="bd-sheet-menu-item">
            <div class="bd-sheet-menu-icon"><span class="material-symbols-outlined">description</span></div>
            <div class="bd-sheet-menu-text"><strong>Terms & Cancellation Policy</strong><span>Read booking policies</span></div>
            <span class="material-symbols-outlined bd-sheet-menu-arrow">chevron_right</span>
          </a>
        </div>
        <div class="bd-sheet-footer">
          <p>Bro Dewata • Premium Bali Mobility System</p>
          <span>v2.4.0</span>
        </div>
      </div>
    </div>
  </div>

  <!-- iOS Safari Install Guide Bottom Sheet -->
  <div id="bd-ios-install-sheet" class="bd-bottom-sheet" aria-hidden="true" role="dialog" aria-label="Install on iPhone">
    <div class="bd-sheet-backdrop" data-close-sheet="bd-ios-install-sheet"></div>
    <div class="bd-sheet-content">
      <div class="bd-sheet-handle"></div>
      <div class="bd-sheet-header">
        <div>
          <h3 class="bd-sheet-title">Install on iPhone</h3>
          <p class="bd-sheet-subtitle">Add Bro Dewata to your Home Screen</p>
        </div>
        <button type="button" class="bd-sheet-close-btn" data-close-sheet="bd-ios-install-sheet" aria-label="Close guide"><span class="material-symbols-outlined">close</span></button>
      </div>
      <div class="bd-sheet-body">
        <div class="bd-ios-step">
          <div class="bd-ios-step-num">1</div>
          <div class="bd-ios-step-text">Tap the <strong>Share</strong> button <span class="material-symbols-outlined" style="font-size:16px;color:#006e2e;vertical-align:middle;">ios_share</span> at the bottom of Safari.</div>
        </div>
        <div class="bd-ios-step">
          <div class="bd-ios-step-num">2</div>
          <div class="bd-ios-step-text">Scroll down and tap <strong>Add to Home Screen</strong> <span class="material-symbols-outlined" style="font-size:16px;color:#006e2e;vertical-align:middle;">add_box</span>.</div>
        </div>
        <div class="bd-ios-step">
          <div class="bd-ios-step-num">3</div>
          <div class="bd-ios-step-text">Tap <strong>Add</strong> at top right to launch as a standalone app!</div>
        </div>
        <button type="button" class="bd-sheet-btn primary" data-close-sheet="bd-ios-install-sheet" style="margin-top:8px;">Got It</button>
      </div>
    </div>
  </div>

  <link rel="manifest" href="/manifest.json">
  <meta name="theme-color" content="#006e2e">
  <meta name="apple-mobile-web-app-capable" content="yes">
  <meta name="apple-mobile-web-app-status-bar-style" content="default">
  <meta name="apple-mobile-web-app-title" content="Bro Dewata">
  <link rel="stylesheet" href="/static/css/mobile-app-ux.css?v=1">
  <script id="bd-customer-auth-state">window.BRO_DEWATA_CUSTOMER_AUTH = {auth_state_json};</script>
  <script defer src="/static/js/auth-return.js?v=1"></script>
  <script src="/static/js/currency_helper.js"></script>
  <script src="/static/js/bottom_sheet.js?v=1"></script>
  <script defer src="/static/js/pwa-install.js?v=1"></script>
"""


def _replace_public_nav(html_text: str, request, customer_user: dict | None) -> str:
    nav_html = _build_public_nav(request, customer_user)
    for pattern in _HEADER_PATTERNS:
        html_text, count = pattern.subn("\n" + nav_html, html_text, count=1)
        if count:
            return html_text
    return html_text


async def _public_nav_middleware(request, call_next):
    response = await call_next(request)
    content_type = response.headers.get("content-type", "")
    if not _should_rewrite_public_nav(request, content_type):
        return response

    body = b""
    async for chunk in response.body_iterator:
        body += chunk

    try:
        html_text = body.decode("utf-8")
    except UnicodeDecodeError:
        return Response(content=body, status_code=response.status_code, headers=dict(response.headers), media_type=getattr(response, "media_type", None), background=getattr(response, "background", None))

    updated_html = _replace_public_nav(html_text, request, _read_customer_user(request))
    headers = dict(response.headers)
    headers.pop("content-length", None)
    return Response(content=updated_html, status_code=response.status_code, headers=headers, media_type=getattr(response, "media_type", None), background=getattr(response, "background", None))


# ---------------------------------------------------------------------------
# Customer account pages
# ---------------------------------------------------------------------------


def _coalesce(*values, fallback="-"):
    for value in values:
        if value not in (None, ""):
            text = str(value).strip()
            if text:
                return text
    return fallback


def _format_account_date(value) -> str:
    if not value:
        return "-"
    if isinstance(value, datetime):
        return value.strftime("%d %b %Y")
    try:
        cleaned = str(value).replace("Z", "+00:00")
        return datetime.fromisoformat(cleaned).strftime("%d %b %Y")
    except Exception:
        return str(value)


def _provider_label(profile: dict) -> str:
    provider = str(profile.get("provider") or "").lower()
    identities = profile.get("provider_identities") or {}
    identity_text = " ".join(str(key).lower() for key in identities.keys())
    haystack = f"{provider} {identity_text}"
    if "google" in haystack:
        return "Google"
    if "apple" in haystack:
        return "Apple"
    if "password" in haystack:
        return "Email"
    return "Email / Firebase"


async def _load_customer_profile(customer_user: dict) -> dict:
    try:
        from app.core.database import get_collection
        users_col = get_collection("users")
        firebase_uid = customer_user.get("sub")
        email = customer_user.get("email")
        profile = await users_col.find_one({"firebase_uid": firebase_uid} if firebase_uid else {"email": email})
        return profile or {}
    except Exception:
        return {}


def _build_account_shell(title: str, heading: str, subtitle: str, body: str, customer_user: dict) -> str:
    name = html.escape(_display_name(customer_user))
    safe_title = html.escape(title)
    safe_heading = html.escape(heading)
    safe_subtitle = html.escape(subtitle)
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1.0"><title>{safe_title} - Bro Dewata</title><link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin><link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800;900&display=swap" rel="stylesheet"><link href="https://fonts.googleapis.com/css2?family=Material+Symbols+Outlined:wght,FILL@100..700,0..1&display=swap" rel="stylesheet"><style>
    :root {{ --surface:#f8f9fa; --card:#fff; --text:#111827; --muted:#6b7280; --green:#00b14f; --green-dark:#006e2e; --green-soft:#e6f7ed; --border:#e5e7eb; --shadow:0 24px 70px rgba(17,24,39,.10); }} * {{ box-sizing: border-box; }} body {{ margin:0; background:radial-gradient(circle at 18% 0%, rgba(0,177,79,.10), transparent 34%), var(--surface); color:var(--text); font-family:Inter,system-ui,sans-serif; -webkit-font-smoothing:antialiased; }} a {{ color:inherit; text-decoration:none; }} .account-main {{ width:min(1180px, calc(100% - 40px)); margin:0 auto; padding:56px 0 96px; }} .account-hero {{ display:grid; grid-template-columns:minmax(0,1fr) auto; gap:24px; align-items:end; margin-bottom:24px; }} .account-eyebrow {{ margin:0 0 12px; color:var(--green-dark); font-size:12px; font-weight:900; letter-spacing:.18em; text-transform:uppercase; }} .account-title {{ margin:0 0 12px; font-size:clamp(38px,5vw,68px); line-height:.98; letter-spacing:-.055em; font-weight:900; }} .account-copy {{ margin:0; max-width:680px; color:var(--muted); font-size:17px; line-height:1.75; }} .account-top-actions {{ display:flex; gap:10px; flex-wrap:wrap; justify-content:flex-end; }} .account-btn {{ min-height:46px; display:inline-flex; align-items:center; justify-content:center; gap:8px; border-radius:999px; padding:0 18px; font-size:12px; font-weight:900; letter-spacing:.08em; text-transform:uppercase; border:1px solid var(--border); background:#fff; }} .account-btn.primary {{ background:var(--green); border-color:var(--green); color:#fff; }} .account-grid {{ display:grid; grid-template-columns:minmax(0,1.18fr) minmax(320px,.82fr); gap:24px; align-items:start; }} .account-card {{ background:rgba(255,255,255,.94); border:1px solid rgba(229,231,235,.9); border-radius:30px; padding:28px; box-shadow:var(--shadow); }} .profile-head {{ display:flex; align-items:center; gap:18px; margin-bottom:22px; }} .profile-avatar {{ width:76px; height:76px; border-radius:24px; display:grid; place-items:center; background:linear-gradient(135deg,var(--green-soft),#fff); color:var(--green-dark); font-size:24px; font-weight:900; border:1px solid rgba(0,110,46,.12); overflow:hidden; flex:0 0 auto; }} .profile-avatar img {{ width:100%; height:100%; object-fit:cover; }} .profile-name {{ margin:0 0 6px; font-size:28px; line-height:1.1; letter-spacing:-.035em; font-weight:900; overflow-wrap:anywhere; }} .profile-email {{ margin:0; color:var(--muted); line-height:1.45; overflow-wrap:anywhere; }} .badge-row {{ display:flex; flex-wrap:wrap; gap:8px; margin-top:14px; }} .badge {{ display:inline-flex; align-items:center; gap:6px; min-height:30px; padding:0 11px; border-radius:999px; background:var(--green-soft); color:var(--green-dark); font-size:12px; font-weight:900; }} .badge.neutral {{ background:#f3f4f6; color:#374151; }} .detail-grid {{ display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:12px; }} .detail-item {{ border:1px solid var(--border); border-radius:20px; padding:16px; background:#fbfffc; min-width:0; }} .detail-label {{ margin:0 0 8px; color:var(--muted); font-size:11px; font-weight:900; letter-spacing:.12em; text-transform:uppercase; }} .detail-value {{ margin:0; font-size:15px; font-weight:800; color:var(--text); overflow-wrap:anywhere; line-height:1.45; }} .section-title {{ margin:0 0 14px; font-size:20px; line-height:1.2; letter-spacing:-.025em; font-weight:900; }} .quick-stack {{ display:grid; gap:11px; }} .quick-link {{ display:flex; align-items:center; justify-content:space-between; gap:16px; border:1px solid var(--border); border-radius:20px; background:#fff; padding:15px 16px; }} .quick-link strong {{ display:block; font-size:14px; margin-bottom:3px; }} .quick-link span {{ color:var(--muted); font-size:12px; line-height:1.35; }} .icon-pill {{ width:38px; height:38px; border-radius:14px; display:grid; place-items:center; background:var(--green-soft); color:var(--green-dark); flex:0 0 auto; }} .empty-state {{ margin-top:24px; border:1px dashed rgba(0,110,46,.28); border-radius:24px; padding:22px; background:linear-gradient(135deg,rgba(230,247,237,.65),rgba(255,255,255,.92)); }} .empty-state p {{ margin:0 0 16px; color:var(--muted); line-height:1.65; }} .draft-chip {{ display:inline-flex; align-items:center; gap:8px; border-radius:999px; background:#fff; border:1px solid var(--border); padding:9px 12px; color:#374151; font-size:12px; font-weight:800; }} @media(max-width:900px) {{ .account-main {{ width:min(100% - 32px,1180px); padding:38px 0 72px; }} .account-hero,.account-grid {{ grid-template-columns:1fr; }} .account-top-actions {{ justify-content:flex-start; }} .account-card {{ border-radius:26px; padding:22px; }} .detail-grid {{ grid-template-columns:1fr; }} .profile-head {{ align-items:flex-start; }} .profile-avatar {{ width:64px; height:64px; border-radius:20px; }} .profile-name {{ font-size:24px; }} .account-title {{ font-size:42px; }} .account-copy {{ font-size:15px; }} }}
  </style></head><body><header class="site-header"></header><main class="account-main"><section class="account-hero"><div><p class="account-eyebrow">Customer Account</p><h1 class="account-title">{safe_heading}</h1><p class="account-copy">Hi {name}, {safe_subtitle}</p></div><div class="account-top-actions"><a class="account-btn" href="/transportation">Continue Booking</a><a class="account-btn primary" href="/account/bookings">My Bookings</a></div></section>{body}</main></body></html>"""


def _profile_dashboard_body(customer_user: dict, profile: dict) -> str:
    display_name = _coalesce(profile.get("full_name"), customer_user.get("name"), customer_user.get("email"), fallback="Customer")
    email = _coalesce(profile.get("email"), customer_user.get("email"), fallback="-")
    initials = html.escape(_initials(display_name))
    provider = html.escape(_provider_label(profile))
    verified = bool(profile.get("email_verified"))
    verified_label = "Verified" if verified else "Not verified yet"
    verified_class = "badge" if verified else "badge neutral"
    member_since = html.escape(_format_account_date(profile.get("created_at")))
    last_login = html.escape(_format_account_date(profile.get("last_login_at")))
    photo_url = str(profile.get("photo_url") or "").strip()
    if photo_url.startswith(("http://", "https://")):
        avatar = f'<span class="profile-avatar"><img src="{html.escape(photo_url)}" alt="{html.escape(display_name)} avatar"></span>'
    else:
        avatar = f'<span class="profile-avatar">{initials}</span>'
    return f"""
    <section class="account-grid"><div><article class="account-card"><div class="profile-head">{avatar}<div><h2 class="profile-name">{html.escape(display_name)}</h2><p class="profile-email">{html.escape(email)}</p><div class="badge-row"><span class="{verified_class}"><span class="material-symbols-outlined" style="font-size:16px">verified</span>{verified_label}</span><span class="badge neutral"><span class="material-symbols-outlined" style="font-size:16px">passkey</span>{provider}</span></div></div></div><div class="detail-grid"><div class="detail-item"><p class="detail-label">Name</p><p class="detail-value">{html.escape(display_name)}</p></div><div class="detail-item"><p class="detail-label">Email</p><p class="detail-value">{html.escape(email)}</p></div><div class="detail-item"><p class="detail-label">Provider</p><p class="detail-value">{provider}</p></div><div class="detail-item"><p class="detail-label">Email Status</p><p class="detail-value">{verified_label}</p></div><div class="detail-item"><p class="detail-label">Member Since</p><p class="detail-value">{member_since}</p></div><div class="detail-item"><p class="detail-label">Last Login</p><p class="detail-value">{last_login}</p></div></div><div class="empty-state"><h3 class="section-title">Booking draft</h3><p>We will restore unfinished booking details in this browser after login when available.</p><span class="draft-chip"><span class="material-symbols-outlined" style="font-size:17px">inventory_2</span>Context restore enabled</span></div></article></div><aside class="account-card"><h3 class="section-title">Quick actions</h3><div class="quick-stack"><a class="quick-link" href="/account/bookings"><div><strong>My Bookings</strong><span>View upcoming and previous Bro Dewata bookings.</span></div><span class="icon-pill"><span class="material-symbols-outlined">luggage</span></span></a><a class="quick-link" href="/transportation"><div><strong>Continue Booking</strong><span>Start or resume a transport booking flow.</span></div><span class="icon-pill"><span class="material-symbols-outlined">route</span></span></a><a class="quick-link" href="/forgot-password"><div><strong>Reset Password</strong><span>Send a Firebase password reset link to your email.</span></div><span class="icon-pill"><span class="material-symbols-outlined">lock_reset</span></span></a><a class="quick-link" href="/logout"><div><strong>Logout</strong><span>End this customer session on the current device.</span></div><span class="icon-pill"><span class="material-symbols-outlined">logout</span></span></a></div><div class="empty-state"><h3 class="section-title">Booking history</h3><p>Your booking timeline is ready to connect once booking ownership is finalized. For now, new booking flows will preserve your page context after login.</p><a class="account-btn primary" href="/transportation">Browse Services</a></div></aside></section>
    """


def _bookings_body() -> str:
    return """
    <section class="account-grid"><article class="account-card"><h2 class="section-title">My Bookings</h2><div class="empty-state"><h3 class="section-title">No booking timeline yet</h3><p>Your customer booking area is ready. Booking data can be connected here after the booking ownership flow is finalized.</p><div class="account-top-actions" style="justify-content:flex-start"><a class="account-btn primary" href="/transportation">Book Transportation</a><a class="account-btn" href="/packages">Browse Packages</a></div></div></article><aside class="account-card"><h3 class="section-title">Need help?</h3><p class="account-copy">Contact Bro Dewata support from the booking flow if you need availability confirmation or itinerary help.</p></aside></section>
    """


def _register_customer_account_routes(app):
    if getattr(app.state, "brod_customer_account_routes_registered", False):
        return

    @app.get("/account/profile", response_class=HTMLResponse, include_in_schema=False)
    async def customer_profile_page(request: fastapi.Request):
        from app.core.user_session import get_current_customer_user
        customer_user = get_current_customer_user(request)
        profile = await _load_customer_profile(customer_user)
        body = _profile_dashboard_body(customer_user, profile)
        return HTMLResponse(_build_account_shell("Profile", "Your profile", "manage your Bro Dewata customer journey from here.", body, customer_user))

    @app.get("/account/bookings", response_class=HTMLResponse, include_in_schema=False)
    async def customer_bookings_page(request: fastapi.Request):
        from app.core.user_session import get_current_customer_user
        customer_user = get_current_customer_user(request)
        return HTMLResponse(_build_account_shell("My Bookings", "My Bookings", "track booking activity and continue your Bali journey from here.", _bookings_body(), customer_user))

    app.state.brod_customer_account_routes_registered = True


def _custom_fastapi_init(self, *args, **kwargs):
    _ORIGINAL_FASTAPI_INIT(self, *args, **kwargs)
    if not getattr(self.state, "brod_user_auth_router_registered", False):
        try:
            from app.routes import user_auth
            self.include_router(user_auth.router, tags=["Public User Auth"])
            self.state.brod_user_auth_router_registered = True
        except Exception:
            self.state.brod_user_auth_router_registered = False
    _register_customer_account_routes(self)
    if not getattr(self.state, "brod_public_nav_middleware_registered", False):
        self.middleware("http")(_public_nav_middleware)
        self.state.brod_public_nav_middleware_registered = True


fastapi.FastAPI.__init__ = _custom_fastapi_init
