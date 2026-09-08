"""
Bro Dewata – Boutique Tourism Marketplace
Main application entry point.
"""

import html
import json
import logging
import mimetypes
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from urllib.parse import quote

from fastapi import FastAPI, Depends, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response, FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.core.database import connect_to_mongo, close_mongo_connection, get_collection
from app.core.traffic_logging import install_traffic_logging
from app.routes import vendors, master_data, product_factory, admin, vendor_portal, admin_experiences, admin_products, admin_packages, flight_routes
from app.services.customer_profile_service import (
    customer_prefill,
    load_customer_profile,
    normalize_whatsapp,
    update_customer_profile,
)

logger = logging.getLogger(__name__)
from app.core.auth import require_admin, RedirectException


# ---------------------------------------------------------------------------
# Lifespan: DB connect / disconnect
# ---------------------------------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage startup and shutdown events."""
    await connect_to_mongo()
    from app.services.geo_currency_service import get_exchange_rates
    try:
        await get_exchange_rates()
    except Exception as exc:
        logger.warning("[Main] Initial exchange rate fetch failed: %s", exc)

    from app.services.driver_service import DriverService
    from app.services.driver_assignment_service import (
        initialize_assignment_indexes,
        start_assignment_timeout_worker,
        stop_assignment_timeout_worker,
    )
    await DriverService.initialize_indexes()
    await initialize_assignment_indexes()
    start_assignment_timeout_worker()
    yield
    await stop_assignment_timeout_worker()
    await close_mongo_connection()


# ---------------------------------------------------------------------------
# Application factory
# ---------------------------------------------------------------------------

app = FastAPI(
    title="Bro Dewata – Boutique Tourism Marketplace",
    description="API & SSR backend for the Bro Dewata platform.",
    version="0.1.0",
    lifespan=lifespan,
)

# Lightweight request observability. This only adds structured access logs;
# it does not alter responses, analytics, routing, or bot behavior.
install_traffic_logging(app)

from app.core.config import settings

cors_origins = [
    origin.strip()
    for origin in str(settings.CORS_ALLOW_ORIGINS or "*").split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins or ["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Static files (uploads, css, js, …)
mimetypes.add_type("image/webp", ".webp")
app.mount("/static", StaticFiles(directory="static"), name="static")

# Jinja2 templates
templates = Jinja2Templates(directory="app/templates")
templates.env.globals["BASE_URL"] = settings.BASE_URL

from fastapi.exceptions import RequestValidationError

@app.exception_handler(RedirectException)
async def redirect_exception_handler(request: Request, exc: RedirectException):
    return RedirectResponse(url=exc.url)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    if request.url.path.startswith("/admin"):
        return RedirectResponse(
            url="/admin/login?error=Please+enter+both+email+and+password",
            status_code=302,
        )
    return JSONResponse(
        status_code=422,
        content={"detail": exc.errors()},
    )


# ---------------------------------------------------------------------------
# Customer account profile + global booking prefill
# ---------------------------------------------------------------------------


def _account_e(value) -> str:
    return html.escape(str(value or ""))


def _account_initials(value: str) -> str:
    parts = [part for part in str(value or "").replace("@", " ").replace(".", " ").split() if part]
    if not parts:
        return "BD"
    return "".join(part[0] for part in parts[:2]).upper()


def _account_date(value, *, with_time: bool = False) -> str:
    if not value:
        return "-"
    dt = value
    if not isinstance(dt, datetime):
        try:
            dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except Exception:
            return str(value)
    fmt = "%d %b %Y, %H:%M" if with_time else "%d %b %Y"
    return dt.strftime(fmt)


def _account_provider(profile: dict, customer_user: dict) -> str:
    provider = str(profile.get("provider") or customer_user.get("provider") or "").lower()
    identities = profile.get("provider_identities") or {}
    haystack = f"{provider} {' '.join(str(key).lower() for key in identities.keys())}"
    if "google" in haystack:
        return "Google"
    if "apple" in haystack:
        return "Apple"
    if "password" in haystack or "firebase" in haystack or provider:
        return "Email / Firebase"
    return "Email / Firebase"


def _profile_html(request: Request, customer_user: dict, profile: dict) -> str:
    try:
        import app as app_package
        nav_html = app_package._build_public_nav(request, customer_user)
    except Exception:
        nav_html = '<header class="site-header"></header>'

    display_name = str(profile.get("full_name") or customer_user.get("name") or customer_user.get("email") or "Customer").strip()
    email = str(profile.get("email") or customer_user.get("email") or "-").strip()
    provider = _account_provider(profile, customer_user)
    email_verified = bool(profile.get("email_verified"))
    email_status = "Verified" if email_verified else "Not verified yet"
    whatsapp = str(profile.get("whatsapp") or profile.get("phone") or "").strip()
    country = str(profile.get("country") or "").strip()
    member_since = _account_date(profile.get("created_at"))
    last_login = _account_date(profile.get("last_login_at"), with_time=True)
    initials = _account_initials(display_name)
    photo_url = str(profile.get("photo_url") or "").strip()
    avatar = f'<img src="{_account_e(photo_url)}" alt="{_account_e(display_name)} avatar">' if photo_url.startswith(("http://", "https://")) else _account_e(initials)
    verified_class = "ok" if email_verified else "neutral"
    wa_display = whatsapp or "Add WhatsApp number"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Profile - Bro Dewata</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800;900&display=swap" rel="stylesheet">
  <link href="https://fonts.googleapis.com/css2?family=Material+Symbols+Outlined:wght,FILL@100..700,0..1&display=swap" rel="stylesheet">
  <style>
    :root{{--surface:#f8f9fa;--card:#fff;--text:#111827;--muted:#6b7280;--green:#00b14f;--green-dark:#006e2e;--green-soft:#e6f7ed;--border:#e5e7eb;--shadow:0 24px 70px rgba(17,24,39,.10)}}
    *{{box-sizing:border-box}}body{{margin:0;background:radial-gradient(circle at 18% 0%,rgba(0,177,79,.10),transparent 34%),var(--surface);color:var(--text);font-family:Inter,system-ui,sans-serif;-webkit-font-smoothing:antialiased}}a{{color:inherit;text-decoration:none}}
    .account-main{{width:min(1180px,calc(100% - 40px));margin:0 auto;padding:56px 0 96px}}.account-hero{{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:24px;align-items:end;margin-bottom:24px}}.account-eyebrow{{margin:0 0 12px;color:var(--green-dark);font-size:12px;font-weight:900;letter-spacing:.18em;text-transform:uppercase}}.account-title{{margin:0 0 12px;font-size:clamp(38px,5vw,68px);line-height:.98;letter-spacing:-.055em;font-weight:900}}.account-copy{{margin:0;max-width:680px;color:var(--muted);font-size:17px;line-height:1.75}}.account-top-actions{{display:flex;gap:10px;flex-wrap:wrap;justify-content:flex-end}}.account-btn{{min-height:46px;display:inline-flex;align-items:center;justify-content:center;gap:8px;border-radius:999px;padding:0 18px;font-size:12px;font-weight:900;letter-spacing:.08em;text-transform:uppercase;border:1px solid var(--border);background:#fff;cursor:pointer}}.account-btn.primary{{background:var(--green);border-color:var(--green);color:#fff}}
    .account-grid{{display:grid;grid-template-columns:minmax(0,1.18fr) minmax(320px,.82fr);gap:24px;align-items:start}}.account-card{{background:rgba(255,255,255,.94);border:1px solid rgba(229,231,235,.9);border-radius:30px;padding:28px;box-shadow:var(--shadow)}}.profile-head{{display:flex;align-items:center;gap:18px;margin-bottom:22px}}.profile-avatar{{width:76px;height:76px;border-radius:24px;display:grid;place-items:center;background:linear-gradient(135deg,var(--green-soft),#fff);color:var(--green-dark);font-size:24px;font-weight:900;border:1px solid rgba(0,110,46,.12);overflow:hidden;flex:0 0 auto}}.profile-avatar img{{width:100%;height:100%;object-fit:cover}}.profile-name{{margin:0 0 6px;font-size:28px;line-height:1.1;letter-spacing:-.035em;font-weight:900;overflow-wrap:anywhere}}.profile-email{{margin:0;color:var(--muted);line-height:1.45;overflow-wrap:anywhere}}.badge-row{{display:flex;flex-wrap:wrap;gap:8px;margin-top:14px}}.badge{{display:inline-flex;align-items:center;gap:6px;min-height:30px;padding:0 11px;border-radius:999px;background:var(--green-soft);color:var(--green-dark);font-size:12px;font-weight:900}}.badge.neutral{{background:#f3f4f6;color:#374151}}
    .detail-grid{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}}.detail-item{{border:1px solid var(--border);border-radius:20px;padding:16px;background:#fbfffc;min-width:0}}.detail-label{{margin:0 0 8px;color:var(--muted);font-size:11px;font-weight:900;letter-spacing:.12em;text-transform:uppercase}}.detail-value{{margin:0;font-size:15px;font-weight:800;color:var(--text);overflow-wrap:anywhere;line-height:1.45}}.form-grid{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;margin-top:18px}}.form-field label{{display:block;margin:0 0 8px;color:var(--muted);font-size:11px;font-weight:900;letter-spacing:.12em;text-transform:uppercase}}.form-field input{{width:100%;min-height:48px;border:1px solid var(--border);border-radius:16px;padding:0 14px;font:inherit;font-weight:800;background:#fff}}.form-field input:focus{{outline:3px solid rgba(0,177,79,.18);border-color:var(--green)}}.form-status{{margin:12px 0 0;font-size:13px;font-weight:800;color:var(--green-dark)}}.section-title{{margin:0 0 14px;font-size:20px;line-height:1.2;letter-spacing:-.025em;font-weight:900}}.quick-stack{{display:grid;gap:11px}}.quick-link{{display:flex;align-items:center;justify-content:space-between;gap:16px;border:1px solid var(--border);border-radius:20px;background:#fff;padding:15px 16px}}.quick-link strong{{display:block;font-size:14px;margin-bottom:3px}}.quick-link span{{color:var(--muted);font-size:12px;line-height:1.35}}.icon-pill{{width:38px;height:38px;border-radius:14px;display:grid;place-items:center;background:var(--green-soft);color:var(--green-dark);flex:0 0 auto}}.empty-state{{margin-top:24px;border:1px dashed rgba(0,110,46,.28);border-radius:24px;padding:22px;background:linear-gradient(135deg,rgba(230,247,237,.65),rgba(255,255,255,.92))}}.empty-state p{{margin:0 0 16px;color:var(--muted);line-height:1.65}}.draft-chip{{display:inline-flex;align-items:center;gap:8px;border-radius:999px;background:#fff;border:1px solid var(--border);padding:9px 12px;color:#374151;font-size:12px;font-weight:800}}
    @media(max-width:900px){{.account-main{{width:min(100% - 32px,1180px);padding:38px 0 72px}}.account-hero,.account-grid{{grid-template-columns:1fr}}.account-top-actions{{justify-content:flex-start}}.account-card{{border-radius:26px;padding:22px}}.detail-grid,.form-grid{{grid-template-columns:1fr}}.profile-head{{align-items:flex-start}}.profile-avatar{{width:64px;height:64px;border-radius:20px}}.profile-name{{font-size:24px}}.account-title{{font-size:42px}}.account-copy{{font-size:15px}}}}
  </style>
</head>
<body>
  {nav_html}
  <main class="account-main">
    <section class="account-hero"><div><p class="account-eyebrow">Customer Account</p><h1 class="account-title">Your profile</h1><p class="account-copy">Hi {_account_e(display_name)}, manage your Bro Dewata customer journey from here.</p></div><div class="account-top-actions"><a class="account-btn" href="/transportation">Continue Booking</a><a class="account-btn primary" href="/account/bookings">My Bookings</a></div></section>
    <section class="account-grid">
      <div><article class="account-card"><div class="profile-head"><span class="profile-avatar">{avatar}</span><div><h2 class="profile-name">{_account_e(display_name)}</h2><p class="profile-email">{_account_e(email)}</p><div class="badge-row"><span class="badge {verified_class}"><span class="material-symbols-outlined" style="font-size:16px">verified</span>{_account_e(email_status)}</span><span class="badge neutral"><span class="material-symbols-outlined" style="font-size:16px">passkey</span>{_account_e(provider)}</span></div></div></div>
        <div class="detail-grid"><div class="detail-item"><p class="detail-label">Name</p><p class="detail-value" id="detail-name">{_account_e(display_name)}</p></div><div class="detail-item"><p class="detail-label">Email</p><p class="detail-value">{_account_e(email)}</p></div><div class="detail-item"><p class="detail-label">Provider</p><p class="detail-value">{_account_e(provider)}</p></div><div class="detail-item"><p class="detail-label">Email Status</p><p class="detail-value">{_account_e(email_status)}</p></div><div class="detail-item"><p class="detail-label">WhatsApp</p><p class="detail-value" id="detail-whatsapp">{_account_e(wa_display)}</p></div><div class="detail-item"><p class="detail-label">Country</p><p class="detail-value" id="detail-country">{_account_e(country or '-')}</p></div><div class="detail-item"><p class="detail-label">Member Since</p><p class="detail-value">{_account_e(member_since)}</p></div><div class="detail-item"><p class="detail-label">Last Login</p><p class="detail-value">{_account_e(last_login)}</p></div></div>
        <form id="profile-form" class="form-grid"><div class="form-field"><label>Name</label><input name="full_name" value="{_account_e(display_name)}" autocomplete="name"></div><div class="form-field"><label>WhatsApp</label><input name="whatsapp" value="{_account_e(whatsapp)}" autocomplete="tel"></div><div class="form-field"><label>Country</label><input name="country" value="{_account_e(country)}" autocomplete="country-name"></div><div class="form-field"><label>Email</label><input value="{_account_e(email)}" disabled></div><div style="grid-column:1/-1;display:flex;justify-content:flex-end"><button class="account-btn primary" type="submit">Save Profile</button></div></form><p id="profile-status" class="form-status" aria-live="polite"></p></article>
      </div>
      <aside class="quick-stack"><article class="account-card"><h2 class="section-title">Quick access</h2><div class="quick-stack"><a class="quick-link" href="/account/bookings"><span><strong>My bookings</strong><span>Review upcoming and past bookings.</span></span><span class="icon-pill"><span class="material-symbols-outlined">receipt_long</span></span></a><a class="quick-link" href="/transportation"><span><strong>Transportation</strong><span>Browse airport transfers and transport.</span></span><span class="icon-pill"><span class="material-symbols-outlined">airport_shuttle</span></span></a><a class="quick-link" href="/destinations"><span><strong>Explore Bali</strong><span>Discover places and travel ideas.</span></span><span class="icon-pill"><span class="material-symbols-outlined">travel_explore</span></span></a></div></article><article class="account-card"><h2 class="section-title">Need help?</h2><p class="account-copy" style="font-size:14px">If something looks wrong with your profile or booking, contact the Bro Dewata team.</p><a class="account-btn" style="margin-top:16px" href="/contact">Contact support</a></article></aside>
    </section>
  </main>
  <script>
    const form = document.getElementById('profile-form');
    const status = document.getElementById('profile-status');
    form?.addEventListener('submit', async (event) => {
      event.preventDefault();
      status.textContent = 'Saving...';
      const payload = Object.fromEntries(new FormData(form).entries());
      try {
        const response = await fetch('/account/profile', { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(payload) });
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || 'Unable to save profile');
        status.textContent = 'Profile saved.';
        document.getElementById('detail-name').textContent = data.profile?.full_name || payload.full_name || '-';
        document.getElementById('detail-whatsapp').textContent = data.profile?.whatsapp || payload.whatsapp || 'Add WhatsApp number';
        document.getElementById('detail-country').textContent = data.profile?.country || payload.country || '-';
      } catch (error) {
        status.textContent = error.message || 'Unable to save profile';
      }
    });
  </script>
</body>
</html>"""
