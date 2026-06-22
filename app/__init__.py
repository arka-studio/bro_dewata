# app package
from __future__ import annotations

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
    self.env.filters["format_rupiah"] = _format_rupiah
    self.env.filters["format_currency"] = _format_currency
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

    if customer_user:
        desktop_actions = f"""
        <div class="bd-nav-user">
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
        mobile_actions = f"""
        <div class="bd-mobile-account-chip"><span class="bd-nav-avatar">{initials}</span><span>{name}</span></div>
        <a class="bd-nav-link" href="/account/profile">Profile</a>
        <a class="bd-nav-link" href="/account/bookings">My Bookings</a>
        <a class="bd-nav-btn bd-nav-btn-secondary" href="/logout">Logout</a>
        """
    else:
        desktop_actions = f"""
        <div class="bd-nav-auth-actions">
          <a class="bd-nav-btn bd-nav-btn-secondary" href="/login?next={next_param}">Login</a>
          <a class="bd-nav-btn bd-nav-btn-primary" href="/register?next={next_param}">Sign Up</a>
        </div>
        """
        mobile_actions = f"""
        <a class="bd-nav-btn bd-nav-btn-secondary" href="/login?next={next_param}">Login</a>
        <a class="bd-nav-btn bd-nav-btn-primary" href="/register?next={next_param}">Sign Up</a>
        """

    return f"""
  <style id="bd-auth-aware-navbar-style">
    .site-header.bd-public-header {{ position: sticky; top: 0; z-index: 50; background: rgba(248,249,250,.92); backdrop-filter: blur(14px); -webkit-backdrop-filter: blur(14px); border-bottom: 1px solid rgba(229,231,235,.9); }}
    .bd-nav-container {{ width: min(1180px, calc(100% - 40px)); margin: 0 auto; }}
    .bd-nav-inner {{ height: 76px; display: flex; align-items: center; justify-content: space-between; gap: 24px; }}
    .bd-brand {{ display: flex; align-items: center; gap: 12px; font-weight: 800; color: var(--green-dark, #006e2e); letter-spacing: -.02em; text-decoration: none; }}
    .bd-brand-mark {{ width: 38px; height: 38px; display: grid; place-items: center; border-radius: 999px; background: var(--green-soft, #e6f7ed); color: var(--green-dark, #006e2e); font-size: 12px; font-weight: 800; flex: 0 0 auto; }}
    .bd-desktop-nav {{ display: flex; align-items: center; gap: 30px; }}
    .bd-nav-link {{ position: relative; font-size: 14px; font-weight: 600; color: #3d4a3d; text-decoration: none; }}
    .bd-nav-link:hover, .bd-nav-link.active {{ color: var(--green-dark, #006e2e); }}
    .bd-desktop-nav .bd-nav-link.active::after {{ content: ""; position: absolute; left: 0; right: 0; bottom: -12px; height: 2px; border-radius: 999px; background: var(--green, #00b14f); }}
    .bd-nav-btn {{ display: inline-flex; min-height: 46px; align-items: center; justify-content: center; gap: 8px; border-radius: 999px; padding: 0 22px; font-size: 12px; font-weight: 800; letter-spacing: .08em; text-transform: uppercase; text-decoration: none; transition: .2s; }}
    .bd-nav-btn:hover {{ transform: translateY(-1px); }}
    .bd-nav-btn-primary {{ background: var(--green, #00b14f); color: #fff; border: 1px solid var(--green, #00b14f); }}
    .bd-nav-btn-primary:hover {{ background: var(--green-dark, #006e2e); border-color: var(--green-dark, #006e2e); }}
    .bd-nav-btn-secondary {{ background: var(--card, #fff); color: var(--text, #111827); border: 1px solid var(--border, #e5e7eb); }}
    .bd-nav-btn-secondary:hover {{ color: var(--green-dark, #006e2e); border-color: var(--green, #00b14f); }}
    .bd-nav-auth-actions, .bd-nav-user {{ display: flex; align-items: center; gap: 12px; }}
    .bd-nav-account {{ position: relative; }}
    .bd-nav-account summary {{ list-style: none; display: inline-flex; min-height: 46px; align-items: center; gap: 10px; cursor: pointer; border: 1px solid var(--border, #e5e7eb); border-radius: 999px; background: #fff; padding: 4px 14px 4px 5px; color: var(--text, #111827); font-weight: 800; }}
    .bd-nav-account summary::-webkit-details-marker {{ display: none; }}
    .bd-nav-avatar {{ width: 36px; height: 36px; display: inline-grid; place-items: center; border-radius: 999px; background: var(--green-soft, #e6f7ed); color: var(--green-dark, #006e2e); font-size: 12px; font-weight: 900; flex: 0 0 auto; }}
    .bd-nav-name {{ max-width: 132px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 13px; }}
    .bd-nav-dropdown {{ position: absolute; right: 0; top: calc(100% + 10px); min-width: 190px; display: grid; gap: 4px; padding: 10px; border: 1px solid var(--border, #e5e7eb); border-radius: 18px; background: #fff; box-shadow: 0 18px 42px rgba(17,24,39,.14); }}
    .bd-nav-dropdown a {{ padding: 10px 12px; border-radius: 12px; color: #374151; font-size: 14px; font-weight: 700; text-decoration: none; }}
    .bd-nav-dropdown a:hover {{ background: var(--green-soft, #e6f7ed); color: var(--green-dark, #006e2e); }}
    .bd-mobile-toggle {{ display: none; width: 42px; height: 42px; border: 1px solid var(--border, #e5e7eb); border-radius: 999px; background: var(--card, #fff); color: var(--green-dark, #006e2e); place-items: center; padding: 0; }}
    .bd-mobile-nav {{ display: none; padding: 0 0 18px; gap: 14px; }}
    .bd-mobile-nav.open {{ display: grid; }}
    .bd-mobile-account-chip {{ display: flex; align-items: center; gap: 10px; padding: 10px 12px; border: 1px solid var(--border, #e5e7eb); border-radius: 16px; background: #fff; font-weight: 800; color: var(--text, #111827); }}
    @media (max-width: 980px) {{ .bd-desktop-nav, .bd-nav-auth-actions, .bd-nav-user {{ display: none; }} .bd-mobile-toggle {{ display: inline-grid; }} }}
    @media (max-width: 640px) {{ .bd-nav-container {{ width: min(100% - 32px, 1180px); }} .bd-nav-inner {{ height: 68px; }} .bd-mobile-nav .bd-nav-btn {{ width: 100%; }} }}
  </style>
  <header class="site-header bd-public-header">
    <div class="bd-nav-container bd-nav-inner">
      <a class="bd-brand" href="/" aria-label="Bro Dewata home"><span class="bd-brand-mark">BD</span><span>Bro Dewata</span></a>
      <nav class="bd-desktop-nav" aria-label="Main navigation">
        <a class="{home_class}" href="/">Home</a>
        <a class="{transportation_class}" href="/transportation">Transportation</a>
        <a class="{packages_class}" href="/packages">Packages</a>
      </nav>
      {desktop_actions}
      <button id="mobile-toggle" class="bd-mobile-toggle" aria-label="Open menu"><span class="material-symbols-outlined">menu</span></button>
    </div>
    <nav id="mobile-menu" class="bd-nav-container bd-mobile-nav" aria-label="Mobile navigation">
      <a class="{home_class}" href="/">Home</a>
      <a class="{transportation_class}" href="/transportation">Transportation</a>
      <a class="{packages_class}" href="/packages">Packages</a>
      {mobile_actions}
    </nav>
  </header>
  <script id="bd-customer-auth-state">window.BRO_DEWATA_CUSTOMER_AUTH = {auth_state_json};</script>
  <script defer src="/static/js/auth-return.js?v=1"></script>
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
        return Response(
            content=body,
            status_code=response.status_code,
            headers=dict(response.headers),
            media_type=getattr(response, "media_type", None),
            background=getattr(response, "background", None),
        )

    updated_html = _replace_public_nav(html_text, request, _read_customer_user(request))
    headers = dict(response.headers)
    headers.pop("content-length", None)
    return Response(
        content=updated_html,
        status_code=response.status_code,
        headers=headers,
        media_type=getattr(response, "media_type", None),
        background=getattr(response, "background", None),
    )


def _build_account_shell(title: str, heading: str, body: str, customer_user: dict) -> str:
    name = html.escape(_display_name(customer_user))
    safe_title = html.escape(title)
    safe_heading = html.escape(heading)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{safe_title} - Bro Dewata</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap" rel="stylesheet">
  <link href="https://fonts.googleapis.com/css2?family=Material+Symbols+Outlined:wght,FILL@100..700,0..1&display=swap" rel="stylesheet">
  <style>
    :root {{ --surface:#f8f9fa; --card:#fff; --text:#111827; --muted:#6b7280; --green:#00b14f; --green-dark:#006e2e; --green-soft:#e6f7ed; --border:#e5e7eb; }}
    * {{ box-sizing: border-box; }} body {{ margin:0; background:var(--surface); color:var(--text); font-family:Inter,system-ui,sans-serif; }} a {{ color:inherit; text-decoration:none; }}
    .account-main {{ width:min(960px, calc(100% - 40px)); margin:0 auto; padding:72px 0 96px; }}
    .account-card {{ background:#fff; border:1px solid var(--border); border-radius:28px; padding:32px; box-shadow:0 20px 56px rgba(17,24,39,.08); }}
    .account-eyebrow {{ margin:0 0 12px; color:var(--green-dark); font-size:12px; font-weight:800; letter-spacing:.16em; text-transform:uppercase; }}
    .account-title {{ margin:0 0 12px; font-size:clamp(32px, 4vw, 48px); line-height:1.08; letter-spacing:-.04em; font-weight:800; }}
    .account-copy {{ margin:0 0 24px; color:var(--muted); line-height:1.7; }}
    .account-panel {{ border:1px solid var(--border); border-radius:20px; padding:22px; background:var(--surface); }}
    .account-panel strong {{ color:var(--green-dark); }}
  </style>
</head>
<body>
  <header class="site-header"></header>
  <main class="account-main">
    <section class="account-card">
      <p class="account-eyebrow">Customer Account</p>
      <h1 class="account-title">{safe_heading}</h1>
      <p class="account-copy">Hi {name}, manage your Bro Dewata customer journey from here.</p>
      <div class="account-panel">{body}</div>
    </section>
  </main>
</body>
</html>"""


def _register_customer_account_routes(app):
    if getattr(app.state, "brod_customer_account_routes_registered", False):
        return

    @app.get("/account/profile", response_class=HTMLResponse, include_in_schema=False)
    async def customer_profile_page(request: fastapi.Request):
        from app.core.user_session import get_current_customer_user

        customer_user = get_current_customer_user(request)
        email = html.escape(str(customer_user.get("email") or "-"))
        name = html.escape(_display_name(customer_user))
        body = f"<p><strong>Name:</strong> {name}</p><p><strong>Email:</strong> {email}</p>"
        return HTMLResponse(_build_account_shell("Profile", "Your profile", body, customer_user))

    @app.get("/account/bookings", response_class=HTMLResponse, include_in_schema=False)
    async def customer_bookings_page(request: fastapi.Request):
        from app.core.user_session import get_current_customer_user

        customer_user = get_current_customer_user(request)
        body = "<p>Your customer booking area is ready. Booking data can be connected here after the booking ownership flow is finalized.</p>"
        return HTMLResponse(_build_account_shell("My Bookings", "My Bookings", body, customer_user))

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
