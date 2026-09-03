import pytest
from fastapi.testclient import TestClient
from app.main import app

def test_mobile_app_shell_home_rendering():
    with TestClient(app) as client:
        resp = client.get("/")
        assert resp.status_code == 200
        html = resp.text
        # Check bottom navigation bar existence
        assert "bd-mobile-bottom-nav" in html
        # Check 3 bottom nav items
        assert 'aria-label="Home"' in html
        assert 'aria-label="Booking"' in html
        assert 'aria-label="Account"' in html
        # Check Home is active
        assert 'bd-bottom-nav-item active" href="/"' in html or 'class="bd-bottom-nav-item active" href="/"' in html
        # Check mobile currency selector
        assert "bd-mobile-currency-btn" in html or "bd-mobile-currency-select" in html
        # Check safe-area inset styles
        assert "safe-area-inset-bottom" in html

def test_mobile_app_shell_transportation_rendering():
    with TestClient(app) as client:
        resp = client.get("/transportation")
        assert resp.status_code == 200
        html = resp.text
        # Check bottom navigation bar existence
        assert "bd-mobile-bottom-nav" in html
        # Check Booking item is active on transportation page
        assert 'bd-bottom-nav-item active" href="/transportation"' in html
