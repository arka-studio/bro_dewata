from __future__ import annotations

import html
from urllib.parse import quote

import fastapi
from starlette.responses import HTMLResponse, RedirectResponse

from app.routes.customer_bookings_dashboard_patch import _bookings_body, _load_customer_bookings

_ORIGINAL_FASTAPI_INIT = fastapi.FastAPI.__init__


def _display_name(customer_user: dict | None) -> str:
    if not customer_user:
        return "Customer"
    name = customer_user.get("name") or customer_user.get("email") or "Customer"
    return str(name).strip() or "Customer"


def _public_nav_html(request: fastapi.Request, customer_user: dict | None) -> str:
    """Render the same auth-aware public navbar used by public pages."""
    try:
        from app import _build_public_nav

        return _build_public_nav(request, customer_user)
    except Exception:
        return """
        <header class="site-header bd-public-header">
          <div class="bd-nav-container bd-nav-inner">
            <a class="bd-brand" href="/" aria-label="Bro Dewata home"><img src="/static/uploads/logos/LOGO%20VERTIKAL.webp" alt="Bro Dewata" style="height:50px;width:auto;max-width:178px;object-fit:contain"></a>
          </div>
        </header>
        """


def _build_shell(
    *,
    request: fastapi.Request,
    heading: str,
    subtitle: str,
    body: str,
    customer_user: dict,
) -> str:
    name = html.escape(_display_name(customer_user))
    safe_heading = html.escape(heading)
    safe_subtitle = html.escape(subtitle)
    nav_html = _public_nav_html(request, customer_user)

    return f"""
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>My Bookings - Bro Dewata</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800;900&display=swap" rel="stylesheet">
  <link href="https://fonts.googleapis.com/css2?family=Material+Symbols+Outlined:wght,FILL@100..700,0..1&display=swap" rel="stylesheet">
  <style>
    :root {{
      --surface:#f8f9fa;
      --card:#fff;
      --text:#111827;
      --muted:#6b7280;
      --green:#00b14f;
      --green-dark:#006e2e;
      --green-soft:#e6f7ed;
      --border:#e5e7eb;
      --shadow:0 24px 70px rgba(17,24,39,.10);
    }}
    * {{ box-sizing:border-box; }}
    body {{
      margin:0;
      background:radial-gradient(circle at 18% 0%, rgba(0,177,79,.10), transparent 34%), var(--surface);
      color:var(--text);
      font-family:Inter,system-ui,sans-serif;
      -webkit-font-smoothing:antialiased;
    }}
    a {{ color:inherit; text-decoration:none; }}
    .account-main {{ width:min(1180px, calc(100% - 40px)); margin:0 auto; padding:56px 0 96px; }}
    .account-hero {{ display:grid; grid-template-columns:minmax(0,1fr) auto; gap:24px; align-items:end; margin-bottom:24px; }}
    .account-eyebrow {{ margin:0 0 12px; color:var(--green-dark); font-size:12px; font-weight:900; letter-spacing:.18em; text-transform:uppercase; }}
    .account-title {{ margin:0 0 12px; font-size:clamp(38px,5vw,68px); line-height:.98; letter-spacing:-.055em; font-weight:900; }}
    .account-copy {{ margin:0; max-width:680px; color:var(--muted); font-size:17px; line-height:1.75; }}
    .account-top-actions {{ display:flex; gap:10px; flex-wrap:wrap; justify-content:flex-end; }}
    .account-btn {{ min-height:46px; display:inline-flex; align-items:center; justify-content:center; gap:8px; border-radius:999px; padding:0 18px; font-size:12px; font-weight:900; letter-spacing:.08em; text-transform:uppercase; border:1px solid var(--border); background:#fff; }}
    .account-btn.primary {{ background:var(--green); border-color:var(--green); color:#fff; }}
    .account-grid {{ display:grid; grid-template-columns:minmax(0,1.18fr) minmax(320px,.82fr); gap:24px; align-items:start; }}
    .account-card {{ background:rgba(255,255,255,.94); border:1px solid rgba(229,231,235,.9); border-radius:30px; padding:28px; box-shadow:var(--shadow); }}
    .section-title {{ margin:0 0 14px; font-size:20px; line-height:1.2; letter-spacing:-.025em; font-weight:900; }}
    .quick-stack {{ display:grid; gap:11px; }}
    .quick-link {{ display:flex; align-items:center; justify-content:space-between; gap:16px; border:1px solid var(--border); border-radius:20px; background:#fff; padding:15px 16px; }}
    .quick-link strong {{ display:block; font-size:14px; margin-bottom:3px; }}
    .quick-link span {{ color:var(--muted); font-size:12px; line-height:1.35; }}
    .icon-pill {{ width:38px; height:38px; border-radius:14px; display:grid; place-items:center; background:var(--green-soft); color:var(--green-dark); flex:0 0 auto; }}
    .empty-state {{ margin-top:24px; border:1px dashed rgba(0,110,46,.28); border-radius:24px; padding:22px; background:linear-gradient(135deg,rgba(230,247,237,.65),rgba(255,255,255,.92)); }}
    .empty-state p {{ margin:0 0 16px; color:var(--muted); line-height:1.65; }}
    @media(max-width:900px) {{
      .account-main {{ width:min(100% - 32px,1180px); padding:38px 0 72px; }}
      .account-hero,.account-grid {{ grid-template-columns:1fr; }}
      .account-top-actions {{ justify-content:flex-start; }}
      .account-card {{ border-radius:26px; padding:22px; }}
      .account-title {{ font-size:42px; }}
      .account-copy {{ font-size:15px; }}
    }}
  </style>
</head>
<body>
  {nav_html}
  <main class="account-main">
    <section class="account-hero">
      <div>
        <p class="account-eyebrow">Customer Account</p>
        <h1 class="account-title">{safe_heading}</h1>
        <p class="account-copy">Hi {name}, {safe_subtitle}</p>
      </div>
      <div class="account-top-actions">
        <a class="account-btn" href="/transportation">Continue Booking</a>
        <a class="account-btn primary" href="/account/bookings">My Bookings</a>
      </div>
    </section>
    {body}
  </main>
</body>
</html>
"""


def _install_customer_bookings_nav_patch(app: fastapi.FastAPI) -> None:
    if getattr(app.state, "brod_customer_bookings_nav_patch_registered", False):
        return

    @app.middleware("http")
    async def customer_bookings_nav_patch_middleware(request: fastapi.Request, call_next):
        if request.url.path != "/account/bookings":
            return await call_next(request)

        from app.core.user_session import get_optional_customer_user

        customer_user = get_optional_customer_user(request)
        if not customer_user:
            return RedirectResponse(url=f"/login?next={quote('/account/bookings', safe='')}", status_code=307)

        try:
            bookings = await _load_customer_bookings(customer_user)
            body = _bookings_body(bookings)
        except Exception:
            body = """
            <section class="account-grid">
              <article class="account-card">
                <h2 class="section-title">My Bookings</h2>
                <div class="empty-state">
                  <h3 class="section-title">We could not load your bookings</h3>
                  <p>Please refresh this page or contact Bro Dewata if the issue continues.</p>
                  <div class="account-top-actions" style="justify-content:flex-start">
                    <a class="account-btn primary" href="/account/bookings">Retry</a>
                    <a class="account-btn" href="/transportation">Book Transportation</a>
                  </div>
                </div>
              </article>
              <aside class="account-card">
                <h3 class="section-title">Need help?</h3>
                <p class="account-copy">Contact Bro Dewata support from the booking flow if you need availability confirmation or itinerary help.</p>
              </aside>
            </section>
            """

        html_text = _build_shell(
            request=request,
            heading="My Bookings",
            subtitle="track booking activity and continue your Bali journey from here.",
            body=body,
            customer_user=customer_user,
        )
        return HTMLResponse(html_text)

    app.state.brod_customer_bookings_nav_patch_registered = True


def _custom_fastapi_init(self, *args, **kwargs):
    _ORIGINAL_FASTAPI_INIT(self, *args, **kwargs)
    _install_customer_bookings_nav_patch(self)


fastapi.FastAPI.__init__ = _custom_fastapi_init
