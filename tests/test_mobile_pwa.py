import pytest
from fastapi.testclient import TestClient
from app.main import app

def test_pwa_manifest_endpoint():
    with TestClient(app) as client:
        resp = client.get("/manifest.json")
        assert resp.status_code == 200
        data = resp.json()
        assert data["short_name"] == "Bro Dewata"
        assert data["display"] == "standalone"
        assert data["theme_color"] == "#006e2e"
        assert len(data["icons"]) >= 2
        assert len(data["shortcuts"]) >= 3

def test_pwa_service_worker_endpoint():
    with TestClient(app) as client:
        resp = client.get("/sw.js")
        assert resp.status_code == 200
        assert resp.headers.get("service-worker-allowed") == "/"
        assert "bro-dewata" in resp.text
        assert "addEventListener" in resp.text

def test_pwa_offline_page_endpoint():
    with TestClient(app) as client:
        resp = client.get("/offline")
        assert resp.status_code == 200
        assert "No Internet Connection" in resp.text
        assert "Retry Connection" in resp.text

def test_pwa_tags_and_banner_in_layout():
    with TestClient(app) as client:
        resp = client.get("/")
        assert resp.status_code == 200
        html = resp.text
        assert '<link rel="manifest" href="/manifest.json">' in html
        assert 'name="theme-color" content="#006e2e"' in html
        assert 'name="apple-mobile-web-app-capable" content="yes"' in html
        assert 'id="bd-pwa-banner"' in html
        assert 'id="bd-ios-install-sheet"' in html
        assert '/static/js/pwa-install.js' in html
