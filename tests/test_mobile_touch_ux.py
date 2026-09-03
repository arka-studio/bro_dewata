import pytest
from fastapi.testclient import TestClient
from app.main import app

def test_mobile_touch_ux_css_link():
    with TestClient(app) as client:
        resp = client.get("/")
        assert resp.status_code == 200
        assert "/static/css/mobile-app-ux.css" in resp.text

def test_mobile_snap_carousels_in_templates():
    with TestClient(app) as client:
        # Check Home
        resp = client.get("/")
        assert resp.status_code == 200
        assert "bd-snap-carousel" in resp.text
        assert "bd-snap-card" in resp.text

        # Check Packages
        resp_pkg = client.get("/packages")
        assert resp_pkg.status_code == 200
        assert "bd-snap-carousel" in resp_pkg.text
        assert "bd-snap-card" in resp_pkg.text

        # Check Airport Transfer Result
        resp_result = client.get("/transportation/airport-transfer/result")
        assert resp_result.status_code == 200
        assert "bd-sticky-transfer-bar" in resp_result.text
        assert "bd-sticky-cta-btn" in resp_result.text
