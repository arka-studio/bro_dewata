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
        <form id="profile-form" class="form-grid"><div class="form-field"><label>Name</label><input name="full_name" value="{_account_e(display_name)}" autocomplete="name"></div><div class="form-field"><label>WhatsApp / Phone</label><input name="whatsapp" value="{_account_e(whatsapp)}" placeholder="+628123456789" inputmode="tel" autocomplete="tel"></div><div class="form-field"><label>Country / Nationality</label><input name="country" value="{_account_e(country)}" placeholder="Indonesia" autocomplete="country-name"></div><div style="grid-column:1/-1;display:flex;gap:10px;align-items:center;flex-wrap:wrap"><button class="account-btn primary" type="submit">Save Profile</button><p id="profile-status" class="form-status"></p></div></form>
        <div class="empty-state"><h3 class="section-title">Booking draft</h3><p>We will restore unfinished booking details in this browser after login when available.</p><span class="draft-chip"><span class="material-symbols-outlined" style="font-size:17px">inventory_2</span>Context restore enabled</span></div></article></div>
      <aside class="account-card"><h3 class="section-title">Quick actions</h3><div class="quick-stack"><a class="quick-link" href="/account/bookings"><div><strong>My Bookings</strong><span>View upcoming and previous Bro Dewata bookings.</span></div><span class="icon-pill"><span class="material-symbols-outlined">luggage</span></span></a><a class="quick-link" href="/transportation"><div><strong>Continue Booking</strong><span>Start or resume a transport booking flow.</span></div><span class="icon-pill"><span class="material-symbols-outlined">route</span></span></a><a class="quick-link" href="/forgot-password"><div><strong>Reset Password</strong><span>Send a Firebase password reset link to your email.</span></div><span class="icon-pill"><span class="material-symbols-outlined">lock_reset</span></span></a><a class="quick-link" href="/logout"><div><strong>Logout</strong><span>End this customer session on the current device.</span></div><span class="icon-pill"><span class="material-symbols-outlined">logout</span></span></a></div><div class="empty-state"><h3 class="section-title">Booking history</h3><p>Your booking timeline is ready to connect once booking ownership is finalized. New booking flows will preserve your profile context after login.</p><a class="account-btn primary" href="/transportation">Browse Services</a></div></aside>
    </section>
  </main>
  <script>
    document.getElementById('profile-form').addEventListener('submit', async function(event) {{
      event.preventDefault();
      const status = document.getElementById('profile-status');
      const payload = Object.fromEntries(new FormData(event.currentTarget).entries());
      status.textContent = 'Saving...';
      try {{
        const response = await fetch('/account/profile', {{method:'PATCH', headers:{{'Content-Type':'application/json'}}, body:JSON.stringify(payload)}});
        const result = await response.json();
        if (!response.ok || !result.ok) throw new Error(result.message || 'Unable to save profile.');
        document.getElementById('detail-name').textContent = result.profile.full_name || payload.full_name || '-';
        document.getElementById('detail-whatsapp').textContent = result.profile.whatsapp || payload.whatsapp || 'Add WhatsApp number';
        document.getElementById('detail-country').textContent = result.profile.country || payload.country || '-';
        status.textContent = 'Profile saved.';
      }} catch (error) {{
        status.textContent = error.message || 'Unable to save profile.';
      }}
    }});
  </script>
</body>
</html>"""


def _build_customer_prefill_script(prefill: dict) -> str:
    safe_payload = json.dumps(prefill or {}, ensure_ascii=False).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    return f"""
<script id="bd-customer-profile-prefill">
window.BRO_DEWATA_CUSTOMER_PREFILL = {safe_payload};
document.addEventListener('DOMContentLoaded', function () {{
  var prefill = window.BRO_DEWATA_CUSTOMER_PREFILL || {{}};
  var fieldNames = {{
    full_name: ['full_name', 'customer_name', 'name'],
    email: ['email', 'customer_email'],
    whatsapp: ['whatsapp', 'phone', 'customer_whatsapp'],
    country: ['country', 'nationality']
  }};
  Object.keys(fieldNames).forEach(function (key) {{
    var value = prefill[key];
    if (!value) return;
    fieldNames[key].forEach(function (name) {{
      document.querySelectorAll('input[name="' + name + '"], textarea[name="' + name + '"]').forEach(function (field) {{
        if (!field.value) field.value = value;
      }});
    }});
  }});
  var form = document.getElementById('booking-form');
  if (form && (prefill.full_name || prefill.email || prefill.whatsapp)) {{
    form.dataset.customerPrefillApplied = 'true';
  }}
}});
</script>
"""


async def _inject_customer_prefill(response, request: Request, customer_user: dict | None):
    if not customer_user:
        return response

    content_type = response.headers.get("content-type", "")
    if "text/html" not in content_type.lower():
        return response

    profile = await load_customer_profile(customer_user)
    prefill = customer_prefill(customer_user, profile)
    if not any(prefill.get(key) for key in ("full_name", "email", "whatsapp", "country")):
        return response

    body = b""
    async for chunk in response.body_iterator:
        body += chunk

    try:
        html_text = body.decode("utf-8")
    except UnicodeDecodeError:
        return Response(content=body, status_code=response.status_code, headers=dict(response.headers), media_type=getattr(response, "media_type", None), background=getattr(response, "background", None))

    script = _build_customer_prefill_script(prefill)
    if "bd-customer-profile-prefill" not in html_text and "</body>" in html_text:
        html_text = html_text.replace("</body>", script + "</body>", 1)

    headers = dict(response.headers)
    headers.pop("content-length", None)
    return Response(content=html_text, status_code=response.status_code, headers=headers, media_type=getattr(response, "media_type", None), background=getattr(response, "background", None))


@app.middleware("http")
async def customer_profile_override_middleware(request: Request, call_next):
    from app.core.user_session import get_optional_customer_user

    if request.url.path == "/account/profile":
        customer_user = get_optional_customer_user(request)
        if not customer_user:
            return RedirectResponse(url=f"/login?next={quote('/account/profile', safe='')}", status_code=307)

        if request.method in {"PATCH", "POST"}:
            try:
                payload = await request.json()
            except Exception:
                payload = {}
            profile = await update_customer_profile(customer_user, payload)
            return JSONResponse({
                "ok": True,
                "profile": {
                    "full_name": profile.get("full_name") or customer_user.get("name"),
                    "email": profile.get("email") or customer_user.get("email"),
                    "whatsapp": normalize_whatsapp(profile.get("whatsapp") or profile.get("phone") or ""),
                    "country": profile.get("country") or "",
                    "email_verified": bool(profile.get("email_verified")),
                    "member_since": _account_date(profile.get("created_at")),
                    "last_login": _account_date(profile.get("last_login_at"), with_time=True),
                },
            })

        if request.method != "GET":
            return JSONResponse({"ok": False, "message": "Method not allowed"}, status_code=405)

        profile = await load_customer_profile(customer_user)
        return HTMLResponse(_profile_html(request, customer_user, profile))

    response = await call_next(request)
    customer_user = get_optional_customer_user(request)
    return await _inject_customer_prefill(response, request, customer_user)


# ---------------------------------------------------------------------------
# Routers
# ---------------------------------------------------------------------------

from app.core.auth import require_admin

from app.routes import vendors, master_data, product_factory, admin, vendor_portal, admin_experiences, admin_products, admin_packages, admin_rental, admin_rental_delete_patch, admin_rental_delivery_zone_routes, public_transportation_routes, public_airport_transfer_routes, airport_transfer_result_whatsapp_patch, public_destinations, driver_api, admin_drivers, geo_currency_routes, public_airport_transfer_destinations  # noqa: F401
app.include_router(vendors.router, prefix="/admin/vendors", tags=["Admin Vendors"])
app.include_router(master_data.router, prefix="/admin/master-data", tags=["Master Data"])
app.include_router(product_factory.router, prefix="/products", tags=["Product Factory"])
app.include_router(product_factory.manager_router, prefix="/admin/products", tags=["Admin Product Factory"])
app.include_router(admin.router, prefix="/admin", tags=["Admin"])
app.include_router(admin_products.router, tags=["Admin Products"])
app.include_router(admin_packages.router, tags=["Admin Packages"])
app.include_router(vendor_portal.router, prefix="/admin/vendor", tags=["Vendor Portal"])
app.include_router(admin_experiences.router, prefix="/admin/experiences", tags=["Admin Experiences"])
app.include_router(public_destinations.router, prefix="/destinations", tags=["Public Destinations"])
app.include_router(driver_api.router, prefix="/api/driver", tags=["Driver API"])
app.include_router(admin_drivers.router, prefix="/api/admin", tags=["Admin Drivers"])
app.include_router(geo_currency_routes.router, tags=["Currency"])
app.include_router(public_airport_transfer_destinations.router, prefix="/transportation/airport-transfer", tags=["Transportation"])


@app.get("/robots.txt", include_in_schema=False)
async def robots_txt():
    base_url = settings.BASE_URL.rstrip("/")
    content = (
        "User-agent: *\\n"
        "Allow: /\\n"
        "Disallow: /login\\n"
        "Disallow: /register\\n"
        "Disallow: /forgot-password\\n"
        "Disallow: /logout\\n"
        "Disallow: /account/\\n"
        "Disallow: /admin/\\n"
        "Disallow: /api/\\n"
        "Disallow: /auth/\\n"
        "Disallow: /null\\n"
        "\\n"
        f"Sitemap: {base_url}/sitemap.xml\\n"
    )
    return Response(content=content, media_type="text/plain")


@app.get("/sitemap.xml", include_in_schema=False)
async def sitemap_xml():
    base_url = settings.BASE_URL.rstrip("/")
    areas = await get_collection("destination_areas").find(
        {"is_published": True, "is_archived": {"$ne": True}},
        {"slug": 1},
    ).sort([("display_order", 1), ("name", 1)]).to_list(length=1000)
    properties = await get_collection("properties").find(
        {"is_published": {"$ne": False}, "hidden": {"$ne": True}},
        {"slug": 1, "tipe_produk": 1},
    ).to_list(length=5000)
    packages = await get_collection("packages").find(
        {"is_published": True},
        {"slug": 1},
    ).to_list(length=1000)
    rental_products = await get_collection("products").find(
        {
            "category_id": "transport",
            "service_types": "rental",
            "is_published": {"$ne": False},
        },
        {"slug": 1},
    ).to_list(length=100)

    urls = [
        f"{base_url}/",
        f"{base_url}/destinations/",
        f"{base_url}/packages",
        f"{base_url}/packages/custom",
        f"{base_url}/transportation",
        f"{base_url}/transportation/airport-transfer",
        f"{base_url}/transportation/private-drop-off",
        # f"{base_url}/transportation/rental",
        f"{base_url}/explore-experience",
        f"{base_url}/why-choose-bro-dewata",
        f"{base_url}/terms-and-conditions",
    ]
    urls.extend(
        f"{base_url}/destinations/areas/{quote(str(area.get('slug')).strip(), safe='-')}"
        for area in areas
        if str(area.get("slug") or "").strip()
    )
    category_slugs = {
        str(prop.get("tipe_produk") or "").strip().replace("_", "-")
        for prop in properties
        if str(prop.get("tipe_produk") or "").strip()
    }
    urls.extend(f"{base_url}/destinations/{slug}" for slug in sorted(category_slugs))
    urls.extend(
        f"{base_url}/destinations/{str(prop.get('tipe_produk') or 'destination').strip().replace('_', '-')}/{quote(str(prop.get('slug')).strip(), safe='-')}"
        for prop in properties
        if str(prop.get("slug") or "").strip()
    )
    urls.extend(
        f"{base_url}/packages/{quote(str(package.get('slug')).strip(), safe='-')}"
        for package in packages
        if str(package.get("slug") or "").strip()
    )
    urls.extend(
        f"{base_url}/transportation/rental/{quote(str(product.get('slug')).strip(), safe='-')}"
        for product in rental_products
        if str(product.get("slug") or "").strip()
    )
    urlset = "\n".join(
        f"  <url><loc>{html.escape(url)}</loc></url>" for url in urls
    )
    content = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"{urlset}\n"
        "</urlset>\n"
    )
    return Response(content=content, media_type="application/xml")


# ---------------------------------------------------------------------------
# Health-check
# ---------------------------------------------------------------------------

@app.get("/health", tags=["Health"])
async def health_check():
    """Simple liveness probe."""
    return {"status": "ok", "service": "bro-dewata"}


# ---------------------------------------------------------------------------
# Root – renders the Jinja2 base layout
# ---------------------------------------------------------------------------

def _home_image_url(path: str | None) -> str | None:
    if not path:
        return None
    if path.startswith(("http://", "https://", "/")):
        return path
    return f"/{path}"


def _home_price(pricing: dict | None) -> float | None:
    pricing = pricing or {}
    for key in ["min_charge", "base_price", "price_6h", "price_10h", "price_12h"]:
        value = pricing.get(key)
        if value not in (None, "", 0):
            return value
    return None


def _home_label(value: str | None, fallback: str = "Experience") -> str:
    if not value:
        return fallback
    return str(value).replace("_", " ").replace("-", " ").title()


def _property_type(doc: dict) -> str | None:
    t = doc.get("tipe_produk")
    return str(t).strip() if t else None


def _property_rating(doc: dict) -> float:
    source = doc.get("source") or {}
    for value in [source.get("rating"), doc.get("rating")]:
        try:
            rating = float(value or 0)
            if rating > 0:
                return rating
        except (TypeError, ValueError):
            continue
    return 0.0


def _property_reviews(doc: dict) -> int:
    source = doc.get("source") or {}
    for value in [source.get("user_ratings_total"), doc.get("user_ratings_total"), doc.get("reviews")]:
        try:
            reviews = int(value or 0)
            if reviews > 0:
                return reviews
        except (TypeError, ValueError):
            continue
    return 0


def _property_has_images(doc: dict) -> bool:
    images = doc.get("images") or []
    cover_url = doc.get("cover_url")
    return bool(cover_url or images)


def _property_card(doc: dict) -> dict:
    images = doc.get("images") or []
    image = doc.get("cover_url") or (images[0] if images else None)
    return {
        "name": doc.get("nama_tempat") or doc.get("name") or doc.get("slug") or "Bali Destination",
        "slug": doc.get("slug") or "",
        "type": _home_label(_property_type(doc), "Destination"),
        "image": _home_image_url(image) or "/static/images/placeholder-destination.webp",
        "rating": _property_rating(doc),
        "reviews": _property_reviews(doc),
        "href": f"/destinations/{_property_type(doc) or 'destination'}/{doc.get('slug')}" if doc.get("slug") else "#",
    }


@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    featured_destinations = []
    try:
        properties = await get_collection("properties").find(
            {
                "is_published": {"$ne": False},
                "$or": [
                    {"source.rating": {"$gte": 4}},
                    {"rating": {"$gte": 4}},
                ],
            }
        ).sort([("source.rating", -1), ("source.user_ratings_total", -1)]).limit(40).to_list(length=40)
        featured_destinations = [
            _property_card(doc)
            for doc in properties
            if _property_reviews(doc) >= 50 and _property_has_images(doc)
        ][:8]
    except Exception as exc:
        logger.warning("Failed to load featured destinations: %s", exc)

    products = []
    try:
        product_docs = await get_collection("products").find({"is_published": {"$ne": False}}).sort("updated_at", -1).limit(8).to_list(length=8)
        for doc in product_docs:
            transport = doc.get("transport") or {}
            image = doc.get("cover_url") or transport.get("exterior_photo_url") or ((doc.get("images") or [None])[0])
            products.append({
                "name": doc.get("name") or "Bro Dewata Experience",
                "type": _home_label(doc.get("category_id") or doc.get("category"), "Experience"),
                "image": _home_image_url(image) or "/static/images/placeholder-product.webp",
                "price": _home_price(doc.get("pricing")),
                "href": f"/products/{doc.get('slug')}" if doc.get("slug") else "#",
            })
    except Exception as exc:
        logger.warning("Failed to load products: %s", exc)

    return templates.TemplateResponse(
        "index.html",
        {
            "request": request,
            "title": "Bro Dewata — Curated Bali Travel, Transport & Experiences",
            "featured_destinations": featured_destinations,
            "products": products,
        },
    )


@app.get("/manifest.json", include_in_schema=False)
@app.get("/manifest.webmanifest", include_in_schema=False)
async def get_manifest():
    return FileResponse("static/manifest.json", media_type="application/manifest+json")


@app.get("/sw.js", include_in_schema=False)
async def get_service_worker():
    response = FileResponse("static/sw.js", media_type="application/javascript")
    response.headers["Service-Worker-Allowed"] = "/"
    response.headers["Cache-Control"] = "no-cache"
    return response


@app.get("/offline", response_class=HTMLResponse, include_in_schema=False)
async def offline_page(request: Request):
    return templates.TemplateResponse("public/offline.html", {"request": request})

