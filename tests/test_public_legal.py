from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.legal_config import TERMS_AND_CONDITIONS
from app.routes.public_legal import router


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


def test_terms_page_renders_english_customer_and_driver_terms():
    with _client() as client:
        response = client.get("/terms-and-conditions")

    assert response.status_code == 200
    assert '<html lang="en">' in response.text
    assert "Terms and Conditions | Bro Dewata" in response.text
    assert 'id="customer-terms"' in response.text
    assert 'id="driver-terms"' in response.text
    assert "Terms for Customers" in response.text
    assert "Terms for Drivers" in response.text
    assert "PT BERSAMA BISA ADA" in response.text
    assert TERMS_AND_CONDITIONS.version in response.text
    assert "/static/css/legal-page.css?v=1" in response.text
    assert response.headers["cache-control"] == "public, max-age=3600"


def test_current_terms_metadata_exposes_versioned_web_and_driver_urls():
    with _client() as client:
        response = client.get("/api/legal/terms/current")

    assert response.status_code == 200
    payload = response.json()
    assert payload["document"] == "terms_and_conditions"
    assert payload["version"] == TERMS_AND_CONDITIONS.version
    assert payload["locale"] == "en"
    assert payload["url"].endswith("/terms-and-conditions")
    assert payload["customer_url"].endswith("/terms-and-conditions#customer-terms")
    assert payload["driver_url"].endswith("/terms-and-conditions#driver-terms")
