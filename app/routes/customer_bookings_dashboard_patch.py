from __future__ import annotations

import html
from datetime import datetime
from urllib.parse import quote, unquote

import fastapi
from starlette.responses import HTMLResponse, RedirectResponse

_ORIGINAL_FASTAPI_INIT = fastapi.FastAPI.__init__


_SERVICE_LABELS = {
    "airport_transfer": "Airport Transfer",
    "private_drop_off": "Private Drop Off",
    "custom_package": "Custom Package",
    "rental": "Rental",
}

_STATUS_STYLES = {
    "paid": "success",
    "confirmed": "success",
    "completed": "success",
    "pending": "warning",
    "pending_payment": "warning",
    "payment_review": "warning",
    "unpaid": "warning",
    "failed": "danger",
    "cancelled": "danger",
    "expired": "danger",
}

_RIDE_OTP_SERVICE_TYPES = {"airport_transfer", "private_drop_off"}


def _e(value) -> str:
    return html.escape(str(value or ""))


def _coalesce(*values, fallback: str = "-") -> str:
    for value in values:
        if value not in (None, ""):
            text = str(value).strip()
            if text:
                return text
    return fallback


def _format_date(value) -> str:
    if not value:
        return "-"
    if isinstance(value, datetime):
        return value.strftime("%d %b %Y")
    try:
        cleaned = str(value).replace("Z", "+00:00")
        return datetime.fromisoformat(cleaned).strftime("%d %b %Y")
    except Exception:
        return str(value)


def _money(value) -> str:
    try:
        amount = float(value or 0)
    except Exception:
        amount = 0
    if amount <= 0:
        return "On request"
    return "IDR " + f"{amount:,.0f}"


def _labelize(value, fallback: str = "-") -> str:
    text = _coalesce(value, fallback=fallback)
    return text.replace("_", " ").replace("-", " ").title()


def _service_label(booking: dict) -> str:
    service_type = str(booking.get("service_type") or booking.get("module") or "").strip()
    return _SERVICE_LABELS.get(service_type, _labelize(service_type, "Bro Dewata Service"))


def _status_badge(label: str, value: str) -> str:
    raw = str(value or "pending").lower()
    status_class = _STATUS_STYLES.get(raw, "neutral")
    return f'<span class="booking-badge {status_class}"><span>{_e(label)}</span><strong>{_e(_labelize(raw, "Pending"))}</strong></span>'


def _booking_amount(booking: dict) -> str:
    pricing = booking.get("pricing") or {}
    payment = booking.get("payment") or {}
    for key in ("total_estimate", "grand_total", "total", "final_amount", "amount"):
        if pricing.get(key) not in (None, "", 0):
            return _money(pricing.get(key))
    if payment.get("gross_amount") not in (None, "", 0):
        return _money(payment.get("gross_amount"))
    return "On request"


def _booking_route(booking: dict) -> tuple[str, str]:
    details = booking.get("request_details") or {}
    route = booking.get("route") or {}
    pickup = route.get("pickup") or {}
    destination = route.get("destination") or route.get("dropoff") or {}
    pickup_name = _coalesce(
        pickup.get("name") if isinstance(pickup, dict) else pickup,
        details.get("pickup_name"),
        details.get("pickup"),
        fallback="Pickup",
    )
    destination_name = _coalesce(
        destination.get("name") if isinstance(destination, dict) else destination,
        details.get("destination_name"),
        details.get("dropoff_name"),
        details.get("destination"),
        fallback="Destination",
    )
    return pickup_name, destination_name


def _booking_date_time(booking: dict) -> str:
    details = booking.get("request_details") or {}
    date_text = _format_date(_coalesce(details.get("date"), booking.get("trip_date"), booking.get("created_at"), fallback=""))
    time_text = _coalesce(details.get("time"), details.get("start_time"), booking.get("start_time"), fallback="")
    return f"{date_text}{(' · ' + time_text) if time_text else ''}"


def _booking_code(booking: dict) -> str:
    return _coalesce(booking.get("booking_code"), booking.get("code"), str(booking.get("_id") or "")[-8:].upper(), fallback="-")


def _booking_service_type(booking: dict) -> str:
    return str(booking.get("service_type") or booking.get("module") or "").strip()


def _booking_detail_url(booking: dict) -> str:
    code = _booking_code(booking)
    if not code or code == "-":
        return "/account/bookings"
    return f"/account/bookings/{quote(code, safe='')}"


def _ride_otp_block(booking: dict, payment_status: str) -> str:
    if str(payment_status or "").lower() != "paid":
        return ""
    if _booking_service_type(booking) not in _RIDE_OTP_SERVICE_TYPES:
        return ""

    ride_otp = booking.get("ride_otp") or {}
    if ride_otp.get("status") != "active":
        return ""

    code = str(ride_otp.get("code") or "").strip()
    if not code:
        return ""

    grouped = " ".join([code[index:index + 3] for index in range(0, len(code), 3)])
    return f"""
      <div class="ride-otp-box">
        <div><span>Ride OTP</span><strong>{_e(grouped)}</strong></div>
        <p>Give this code to your driver at pickup.</p>
      </div>
    """


def _booking_card(booking: dict) -> str:
    booking_id = str(booking.get("_id") or "")
    code = _booking_code(booking)
    service = _service_label(booking)
    pickup, destination = _booking_route(booking)
    selected_vehicle = booking.get("selected_vehicle") or {}
    vehicle = _coalesce(selected_vehicle.get("label"), selected_vehicle.get("name"), fallback="Vehicle to confirm")
    amount = _booking_amount(booking)
    status = _coalesce(booking.get("status"), fallback="pending")
    payment_status = _coalesce(booking.get("payment_status"), fallback="unpaid")
    date_time = _booking_date_time(booking)
    created = _format_date(booking.get("created_at"))
    ride_otp_block = _ride_otp_block(booking, payment_status)

    primary_cta = ""
    if payment_status.lower() not in {"paid", "settlement", "capture"} and booking_id:
        primary_cta = f'<a class="account-btn primary" href="/bookings/{_e(booking_id)}/payment-method">Continue Payment</a>'

    whatsapp_text = quote(f"Hi Bro Dewata, I need help with booking {code}.")
    detail_url = _booking_detail_url(booking)
    return f"""
    <article class="booking-card">
      <div class="booking-card-head">
        <div>
          <a class="booking-code" href="{_e(detail_url)}">{_e(code)}</a>
          <h3>{_e(service)}</h3>
          <p class="booking-meta">{_e(date_time)}</p>
        </div>
        <div class="booking-badges">{_status_badge('Booking', status)}{_status_badge('Payment', payment_status)}</div>
      </div>
      <div class="booking-route"><span>{_e(pickup)}</span><span class="material-symbols-outlined">arrow_forward</span><span>{_e(destination)}</span></div>
      <div class="booking-detail-grid">
        <div><span>Vehicle</span><strong>{_e(vehicle)}</strong></div>
        <div><span>Total</span><strong>{_e(amount)}</strong></div>
        <div><span>Created</span><strong>{_e(created)}</strong></div>
      </div>
      {ride_otp_block}
      <div class="booking-actions"><a class="account-btn" href="{_e(detail_url)}">View Detail</a>{primary_cta}<a class="account-btn" href="https://wa.me/?text={whatsapp_text}">Contact Bro Dewata</a></div>
    </article>
    """


def _empty_bookings() -> str:
    return """
    <div class="empty-state upgraded-empty">
      <span class="empty-icon material-symbols-outlined">travel_explore</span>
      <h3 class="section-title">No bookings yet</h3>
      <p>You have not created a Bro Dewata booking from this account. Start with transportation or browse packages to plan your Bali trip.</p>
      <div class="account-top-actions" style="justify-content:flex-start"><a class="account-btn primary" href="/transportation">Book Transportation</a><a class="account-btn" href="/packages">Browse Packages</a></div>
    </div>
    """


def _booking_not_found_body() -> str:
    return """
    <section class="account-grid">
      <article class="account-card">
        <h2 class="section-title">Booking not found</h2>
        <div class="empty-state upgraded-empty">
          <span class="empty-icon material-symbols-outlined">search_off</span>
          <h3 class="section-title">We could not open that booking</h3>
          <p>The booking code may be incorrect, or it may belong to a different account.</p>
          <div class="account-top-actions" style="justify-content:flex-start"><a class="account-btn primary" href="/account/bookings">Back to My Bookings</a></div>
        </div>
      </article>
      <aside class="account-card"><h3 class="section-title">Need help?</h3><p class="account-copy">Contact Bro Dewata support if you believe this booking should appear in your account.</p></aside>
    </section>
    """


def _bookings_body(bookings: list[dict]) -> str:
    booking_cards = "".join(_booking_card(booking) for booking in bookings) if bookings else _empty_bookings()
    count_label = f"{len(bookings)} booking{'s' if len(bookings) != 1 else ''} found"
    return f"""
    <style id="bd-account-bookings-dashboard-style">
      .booking-toolbar {{ display:flex; align-items:flex-start; justify-content:space-between; gap:16px; margin-bottom:20px; }}
      .booking-count {{ display:inline-flex; min-height:34px; align-items:center; border-radius:999px; background:var(--green-soft); color:var(--green-dark); padding:0 12px; font-size:12px; font-weight:900; white-space:nowrap; }}
      .booking-list {{ display:grid; gap:14px; }}
      .booking-card {{ border:1px solid var(--border); border-radius:24px; background:#fff; padding:18px; display:grid; gap:16px; }}
      .booking-card-head {{ display:flex; justify-content:space-between; gap:16px; align-items:flex-start; }}
      .booking-code {{ margin:0 0 6px; color:var(--green-dark); font-size:11px; font-weight:900; letter-spacing:.12em; text-transform:uppercase; }}
      .booking-card h3 {{ margin:0 0 8px; font-size:22px; line-height:1.15; letter-spacing:-.03em; }}
      .booking-meta {{ margin:0; color:var(--muted); font-size:13px; line-height:1.5; }}
      .booking-badges {{ display:flex; flex-wrap:wrap; gap:8px; justify-content:flex-end; }}
      .booking-badge {{ display:inline-flex; align-items:center; gap:6px; border-radius:999px; padding:7px 10px; font-size:11px; font-weight:900; background:#f3f4f6; color:#374151; }}
      .booking-badge span {{ color:inherit; opacity:.7; }} .booking-badge.success {{ background:var(--green-soft); color:var(--green-dark); }} .booking-badge.warning {{ background:#fff7dc; color:#8a5a00; }} .booking-badge.danger {{ background:#fff1f1; color:#9b1c1c; }}
      .booking-route {{ display:flex; align-items:center; gap:8px; border-radius:18px; background:#f8faf9; border:1px solid rgba(229,231,235,.9); padding:14px; font-weight:900; line-height:1.35; }}
      .booking-route .material-symbols-outlined {{ color:var(--green-dark); flex:0 0 auto; }}
      .booking-detail-grid {{ display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:10px; }} .booking-detail-grid div {{ border:1px solid var(--border); border-radius:16px; padding:12px; background:#fbfffc; min-width:0; }} .booking-detail-grid span {{ display:block; color:var(--muted); font-size:11px; font-weight:900; text-transform:uppercase; letter-spacing:.08em; margin-bottom:6px; }} .booking-detail-grid strong {{ display:block; overflow-wrap:anywhere; line-height:1.35; }}
      .ride-otp-box {{ display:flex; align-items:center; justify-content:space-between; gap:16px; border:1px solid rgba(0,110,46,.22); border-radius:18px; background:linear-gradient(135deg,rgba(230,247,237,.95),#fff); padding:14px 16px; }}
      .ride-otp-box span {{ display:block; color:var(--green-dark); font-size:11px; font-weight:900; text-transform:uppercase; letter-spacing:.12em; margin-bottom:4px; }}
      .ride-otp-box strong {{ display:block; color:var(--green-dark); font-size:28px; letter-spacing:.10em; line-height:1; }}
      .ride-otp-box p {{ margin:0; color:var(--muted); font-size:12px; font-weight:800; text-align:right; line-height:1.45; max-width:220px; }}
      .booking-actions {{ display:flex; flex-wrap:wrap; gap:10px; }} .upgraded-empty {{ margin-top:0; }} .empty-icon {{ width:48px; height:48px; display:grid; place-items:center; border-radius:18px; background:var(--green-soft); color:var(--green-dark); margin-bottom:14px; }}
      @media(max-width:700px) {{ .booking-toolbar,.booking-card-head {{ display:grid; }} .booking-badges {{ justify-content:flex-start; }} .booking-route {{ align-items:flex-start; flex-wrap:wrap; }} .booking-detail-grid {{ grid-template-columns:1fr; }} .ride-otp-box {{ display:grid; }} .ride-otp-box p {{ text-align:left; max-width:none; }} .booking-actions .account-btn {{ width:100%; }} }}
    </style>
    <section class="account-grid"><article class="account-card"><div class="booking-toolbar"><div><h2 class="section-title">My Bookings</h2><p class="account-copy" style="font-size:14px">Track active transport bookings, payment status, and next actions from one place.</p></div><span class="booking-count">{_e(count_label)}</span></div><div class="booking-list">{booking_cards}</div></article><aside class="account-card"><h3 class="section-title">Need help?</h3><p class="account-copy">Contact Bro Dewata support from the booking flow if you need availability confirmation, payment help, or itinerary changes.</p><div class="empty-state"><h3 class="section-title">Fast actions</h3><div class="quick-stack"><a class="quick-link" href="/transportation"><div><strong>Book Transportation</strong><span>Start airport transfer or private drop-off.</span></div><span class="icon-pill"><span class="material-symbols-outlined">route</span></span></a><a class="quick-link" href="/packages"><div><strong>Browse Packages</strong><span>Explore curated Bali experiences.</span></div><span class="icon-pill"><span class="material-symbols-outlined">map</span></span></a></div></div></aside></section>
    """


def _booking_detail_body(booking: dict, latest_payment: dict | None = None) -> str:
    booking_id = str(booking.get("_id") or "")
    code = _booking_code(booking)
    service = _service_label(booking)
    pickup, destination = _booking_route(booking)
    selected_vehicle = booking.get("selected_vehicle") or {}
    vehicle = _coalesce(selected_vehicle.get("label"), selected_vehicle.get("name"), fallback="Vehicle to confirm")
    amount = _booking_amount(booking)
    status = _coalesce(booking.get("status"), fallback="pending")
    payment_status = _coalesce(booking.get("payment_status"), fallback="unpaid")
    date_time = _booking_date_time(booking)
    created = _format_date(booking.get("created_at"))
    ride_otp_block = _ride_otp_block(booking, payment_status)
    payment_code = _coalesce(
        (latest_payment or {}).get("payment_code"),
        (booking.get("payment") or {}).get("payment_code"),
        fallback="-",
    )
    method = _labelize(
        (latest_payment or {}).get("selected_payment_method") or (booking.get("payment") or {}).get("selected_payment_method"),
        fallback="-",
    )
    driver = booking.get("driver") or booking.get("assigned_driver") or {}
    driver_name = _coalesce(driver.get("name") if isinstance(driver, dict) else driver, fallback="No driver assigned")
    driver_phone = _coalesce(driver.get("phone") if isinstance(driver, dict) else "", driver.get("whatsapp") if isinstance(driver, dict) else "", fallback="-")

    primary_cta = ""
    if payment_status.lower() not in {"paid", "settlement", "capture"} and booking_id:
        primary_cta = f'<a class="account-btn primary" href="/bookings/{_e(booking_id)}/payment-method">Continue Payment</a>'

    whatsapp_text = quote(f"Hi Bro Dewata, I need help with booking {code}.")
    return f"""
    <style id="bd-account-booking-detail-style">
      .detail-shell {{ display:grid; grid-template-columns:minmax(0,1.1fr) minmax(300px,.9fr); gap:24px; align-items:start; }}
      .detail-head {{ display:flex; justify-content:space-between; gap:16px; align-items:flex-start; margin-bottom:20px; }}
      .detail-code {{ margin:0 0 8px; color:var(--green-dark); font-size:12px; font-weight:900; letter-spacing:.14em; text-transform:uppercase; }}
      .detail-title {{ margin:0; font-size:30px; line-height:1.1; letter-spacing:-.04em; }}
      .booking-badges {{ display:flex; flex-wrap:wrap; gap:8px; justify-content:flex-end; }}
      .booking-badge {{ display:inline-flex; align-items:center; gap:6px; border-radius:999px; padding:7px 10px; font-size:11px; font-weight:900; background:#f3f4f6; color:#374151; }}
      .booking-badge span {{ color:inherit; opacity:.7; }} .booking-badge.success {{ background:var(--green-soft); color:var(--green-dark); }} .booking-badge.warning {{ background:#fff7dc; color:#8a5a00; }} .booking-badge.danger {{ background:#fff1f1; color:#9b1c1c; }}
      .detail-route {{ display:flex; align-items:center; gap:10px; border-radius:22px; background:#f8faf9; border:1px solid rgba(229,231,235,.9); padding:18px; font-size:18px; font-weight:900; line-height:1.35; margin-bottom:18px; }}
      .detail-route .material-symbols-outlined {{ color:var(--green-dark); flex:0 0 auto; }}
      .detail-grid {{ display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:12px; }}
      .detail-item {{ border:1px solid var(--border); border-radius:18px; padding:14px; background:#fbfffc; min-width:0; }}
      .detail-item span {{ display:block; color:var(--muted); font-size:11px; font-weight:900; text-transform:uppercase; letter-spacing:.08em; margin-bottom:7px; }}
      .detail-item strong {{ display:block; overflow-wrap:anywhere; line-height:1.35; }}
      .detail-actions {{ display:flex; flex-wrap:wrap; gap:10px; margin-top:20px; }}
      .ride-otp-box {{ display:flex; align-items:center; justify-content:space-between; gap:16px; border:1px solid rgba(0,110,46,.22); border-radius:18px; background:linear-gradient(135deg,rgba(230,247,237,.95),#fff); padding:14px 16px; margin-top:18px; }}
      .ride-otp-box span {{ display:block; color:var(--green-dark); font-size:11px; font-weight:900; text-transform:uppercase; letter-spacing:.12em; margin-bottom:4px; }}
      .ride-otp-box strong {{ display:block; color:var(--green-dark); font-size:28px; letter-spacing:.10em; line-height:1; }}
      .ride-otp-box p {{ margin:0; color:var(--muted); font-size:12px; font-weight:800; text-align:right; line-height:1.45; max-width:220px; }}
      @media(max-width:900px) {{ .detail-shell {{ grid-template-columns:1fr; }} .detail-head {{ display:grid; }} .booking-badges {{ justify-content:flex-start; }} .detail-route {{ flex-wrap:wrap; font-size:16px; }} .detail-grid {{ grid-template-columns:1fr; }} .detail-actions .account-btn {{ width:100%; }} .ride-otp-box {{ display:grid; }} .ride-otp-box p {{ text-align:left; max-width:none; }} }}
    </style>
    <section class="detail-shell">
      <article class="account-card">
        <div class="detail-head">
          <div><p class="detail-code">{_e(code)}</p><h2 class="detail-title">{_e(service)}</h2><p class="account-copy" style="font-size:14px">{_e(date_time)}</p></div>
          <div class="booking-badges">{_status_badge('Booking', status)}{_status_badge('Payment', payment_status)}</div>
        </div>
        <div class="detail-route"><span>{_e(pickup)}</span><span class="material-symbols-outlined">arrow_forward</span><span>{_e(destination)}</span></div>
        <div class="detail-grid">
          <div class="detail-item"><span>Vehicle</span><strong>{_e(vehicle)}</strong></div>
          <div class="detail-item"><span>Total</span><strong>{_e(amount)}</strong></div>
          <div class="detail-item"><span>Created</span><strong>{_e(created)}</strong></div>
          <div class="detail-item"><span>Payment Code</span><strong>{_e(payment_code)}</strong></div>
          <div class="detail-item"><span>Payment Method</span><strong>{_e(method)}</strong></div>
          <div class="detail-item"><span>Driver</span><strong>{_e(driver_name)}</strong></div>
          <div class="detail-item"><span>Driver Contact</span><strong>{_e(driver_phone)}</strong></div>
        </div>
        {ride_otp_block}
        <div class="detail-actions">{primary_cta}<a class="account-btn" href="/account/bookings">Back to My Bookings</a><a class="account-btn" href="https://wa.me/?text={whatsapp_text}">Contact Bro Dewata</a></div>
      </article>
      <aside class="account-card">
        <h3 class="section-title">Booking Progress</h3>
        <p class="account-copy" style="font-size:14px">Use this page to check payment status, pickup details, driver assignment, and ride OTP after payment is confirmed.</p>
        <div class="empty-state"><h3 class="section-title">Need help?</h3><p>Share your booking code when contacting Bro Dewata support.</p><strong>{_e(code)}</strong></div>
      </aside>
    </section>
    """


def _build_shell(heading: str, subtitle: str, body: str, customer_user: dict) -> str:
    name = _e(customer_user.get("name") or customer_user.get("email") or "Customer")
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1.0"><title>My Bookings - Bro Dewata</title><link rel="icon" type="image/webp" href="/static/uploads/logos/LOGO%20VERTIKAL.webp"><link rel="apple-touch-icon" href="/static/uploads/logos/LOGO%20VERTIKAL.webp"><link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin><link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800;900&display=swap" rel="stylesheet"><link href="https://fonts.googleapis.com/css2?family=Material+Symbols+Outlined:wght,FILL@100..700,0..1&display=swap" rel="stylesheet"><style>
    :root {{ --surface:#f8f9fa; --card:#fff; --text:#111827; --muted:#6b7280; --green:#00b14f; --green-dark:#006e2e; --green-soft:#e6f7ed; --border:#e5e7eb; --shadow:0 24px 70px rgba(17,24,39,.10); }} * {{ box-sizing:border-box; }} body {{ margin:0; background:radial-gradient(circle at 18% 0%, rgba(0,177,79,.10), transparent 34%), var(--surface); color:var(--text); font-family:Inter,system-ui,sans-serif; -webkit-font-smoothing:antialiased; }} a {{ color:inherit; text-decoration:none; }} .site-header {{ position:sticky; top:0; z-index:50; background:rgba(248,249,250,.92); backdrop-filter:blur(14px); border-bottom:1px solid rgba(229,231,235,.9); }} .account-nav {{ width:min(1180px,calc(100% - 40px)); margin:0 auto; height:76px; display:flex; align-items:center; justify-content:space-between; gap:20px; }} .brand {{ display:flex; align-items:center; color:var(--green-dark); }} .brand-logo {{ height:50px; width:auto; max-width:178px; display:block; object-fit:contain; }} .nav-links {{ display:flex; gap:18px; align-items:center; }} .nav-links a {{ color:#3d4a3d; font-size:14px; font-weight:800; }} .account-main {{ width:min(1180px, calc(100% - 40px)); margin:0 auto; padding:56px 0 96px; }} .account-hero {{ display:grid; grid-template-columns:minmax(0,1fr) auto; gap:24px; align-items:end; margin-bottom:24px; }} .account-eyebrow {{ margin:0 0 12px; color:var(--green-dark); font-size:12px; font-weight:900; letter-spacing:.18em; text-transform:uppercase; }} .account-title {{ margin:0 0 12px; font-size:clamp(38px,5vw,68px); line-height:.98; letter-spacing:-.055em; font-weight:900; }} .account-copy {{ margin:0; max-width:680px; color:var(--muted); font-size:17px; line-height:1.75; }} .account-top-actions {{ display:flex; gap:10px; flex-wrap:wrap; justify-content:flex-end; }} .account-btn {{ min-height:46px; display:inline-flex; align-items:center; justify-content:center; gap:8px; border-radius:999px; padding:0 18px; font-size:12px; font-weight:900; letter-spacing:.08em; text-transform:uppercase; border:1px solid var(--border); background:#fff; }} .account-btn.primary {{ background:var(--green); border-color:var(--green); color:#fff; }} .account-grid {{ display:grid; grid-template-columns:minmax(0,1.18fr) minmax(320px,.82fr); gap:24px; align-items:start; }} .account-card {{ background:rgba(255,255,255,.94); border:1px solid rgba(229,231,235,.9); border-radius:30px; padding:28px; box-shadow:var(--shadow); }} .section-title {{ margin:0 0 14px; font-size:20px; line-height:1.2; letter-spacing:-.025em; font-weight:900; }} .quick-stack {{ display:grid; gap:11px; }} .quick-link {{ display:flex; align-items:center; justify-content:space-between; gap:16px; border:1px solid var(--border); border-radius:20px; background:#fff; padding:15px 16px; }} .quick-link strong {{ display:block; font-size:14px; margin-bottom:3px; }} .quick-link span {{ color:var(--muted); font-size:12px; line-height:1.35; }} .icon-pill {{ width:38px; height:38px; border-radius:14px; display:grid; place-items:center; background:var(--green-soft); color:var(--green-dark); flex:0 0 auto; }} .empty-state {{ margin-top:24px; border:1px dashed rgba(0,110,46,.28); border-radius:24px; padding:22px; background:linear-gradient(135deg,rgba(230,247,237,.65),rgba(255,255,255,.92)); }} .empty-state p {{ margin:0 0 16px; color:var(--muted); line-height:1.65; }} @media(max-width:900px) {{ .account-nav,.account-main {{ width:min(100% - 32px,1180px); }} .nav-links {{ display:none; }} .account-main {{ padding:38px 0 72px; }} .account-hero,.account-grid {{ grid-template-columns:1fr; }} .account-top-actions {{ justify-content:flex-start; }} .account-card {{ border-radius:26px; padding:22px; }} .account-title {{ font-size:42px; }} .account-copy {{ font-size:15px; }} }}
  </style></head><body><header class="site-header"><div class="account-nav"><a class="brand" href="/" aria-label="Bro Dewata home"><img class="brand-logo" src="/static/uploads/logos/LOGO%20VERTIKAL.webp" alt="Bro Dewata"></a><nav class="nav-links"><a href="/">Home</a><a href="/transportation">Transportation</a><a href="/packages">Packages</a><a href="/account/profile">Profile</a></nav></div></header><main class="account-main"><section class="account-hero"><div><p class="account-eyebrow">Customer Account</p><h1 class="account-title">{_e(heading)}</h1><p class="account-copy">Hi {name}, {_e(subtitle)}</p></div><div class="account-top-actions"><a class="account-btn" href="/transportation">Continue Booking</a><a class="account-btn primary" href="/account/bookings">My Bookings</a></div></section>{body}</main></body></html>"""


async def _load_customer_bookings(customer_user: dict) -> list[dict]:
    from app.core.database import get_collection

    query = _customer_booking_owner_query(customer_user)
    if not query:
        return []

    cursor = get_collection("bookings").find(query).sort("created_at", -1).limit(20)
    return await cursor.to_list(length=20)


def _customer_booking_owner_query(customer_user: dict) -> dict:
    uid = str(customer_user.get("sub") or "").strip()
    email = str(customer_user.get("email") or "").strip().lower()
    if uid:
        return {"customer_uid": uid}
    elif email:
        return {
            "$or": [
                {"customer_email": email},
                {"customer.email": email},
            ]
        }
    return {}


async def _load_customer_booking_by_code(customer_user: dict, booking_code: str) -> dict | None:
    from app.core.database import get_collection

    owner_query = _customer_booking_owner_query(customer_user)
    code = str(booking_code or "").strip()
    if not owner_query or not code:
        return None

    return await get_collection("bookings").find_one(
        {
            "$and": [
                owner_query,
                {
                    "$or": [
                        {"booking_code": code},
                        {"code": code},
                    ]
                },
            ]
        }
    )


async def _load_latest_booking_payment(booking: dict) -> dict | None:
    from app.core.database import get_collection

    booking_id = booking.get("_id")
    booking_code = _booking_code(booking)
    return await get_collection("payments").find_one(
        {
            "$or": [
                {"source.id": booking_id},
                {"source.booking_code": booking_code},
            ]
        },
        sort=[("created_at", -1)],
    )


def _install_customer_bookings_dashboard(app: fastapi.FastAPI) -> None:
    if getattr(app.state, "brod_customer_bookings_dashboard_patch_registered", False):
        return

    @app.middleware("http")
    async def customer_bookings_dashboard_middleware(request: fastapi.Request, call_next):
        path = request.url.path.rstrip("/") or "/"
        is_list_page = path == "/account/bookings"
        is_detail_page = path.startswith("/account/bookings/")
        if not is_list_page and not is_detail_page:
            return await call_next(request)

        from app.core.user_session import get_optional_customer_user

        customer_user = get_optional_customer_user(request)
        if not customer_user:
            return RedirectResponse(url=f"/login?next={quote(request.url.path, safe='')}", status_code=307)

        try:
            if is_detail_page:
                booking_code = unquote(path.rsplit("/", 1)[-1])
                booking = await _load_customer_booking_by_code(customer_user, booking_code)
                if not booking:
                    return HTMLResponse(_build_shell("Booking Not Found", "we could not find that booking in your account.", _booking_not_found_body(), customer_user), status_code=404)
                latest_payment = await _load_latest_booking_payment(booking)
                body = _booking_detail_body(booking, latest_payment)
                html_text = _build_shell("Booking Detail", "review your booking, payment, driver, and pickup details.", body, customer_user)
                return HTMLResponse(html_text)

            bookings = await _load_customer_bookings(customer_user)
            body = _bookings_body(bookings)
        except Exception:
            body = """
            <section class="account-grid"><article class="account-card"><h2 class="section-title">My Bookings</h2><div class="empty-state"><h3 class="section-title">We could not load your bookings</h3><p>Please refresh this page or contact Bro Dewata if the issue continues.</p><div class="account-top-actions" style="justify-content:flex-start"><a class="account-btn primary" href="/account/bookings">Retry</a><a class="account-btn" href="/transportation">Book Transportation</a></div></div></article><aside class="account-card"><h3 class="section-title">Need help?</h3><p class="account-copy">Contact Bro Dewata support from the booking flow if you need availability confirmation or itinerary help.</p></aside></section>
            """
        html_text = _build_shell("My Bookings", "track booking activity and continue your Bali journey from here.", body, customer_user)
        return HTMLResponse(html_text)

    app.state.brod_customer_bookings_dashboard_patch_registered = True


def _custom_fastapi_init(self, *args, **kwargs):
    _ORIGINAL_FASTAPI_INIT(self, *args, **kwargs)
    _install_customer_bookings_dashboard(self)


fastapi.FastAPI.__init__ = _custom_fastapi_init
