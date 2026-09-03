import pytest
from fastapi.testclient import TestClient
from app.main import app

def test_mobile_bottom_sheets_rendering():
    with TestClient(app) as client:
        resp = client.get("/")
        assert resp.status_code == 200
        html = resp.text

        # Check script inclusion
        assert "/static/js/bottom_sheet.js" in html

        # Check Currency Bottom Sheet
        assert 'id="bd-currency-sheet"' in html
        assert 'class="bd-sheet-handle"' in html
        assert 'Select Currency' in html
        assert 'data-currency="IDR"' in html
        assert 'data-currency="USD"' in html
        assert 'data-currency="AUD"' in html
        assert 'data-currency="SGD"' in html
        assert 'data-currency="EUR"' in html
        assert 'data-currency="GBP"' in html
        assert 'data-currency="JPY"' in html
        assert 'data-currency="MYR"' in html
        assert 'data-close-sheet="bd-currency-sheet"' in html

        # Check Account & Concierge Bottom Sheet
        assert 'id="bd-account-sheet"' in html
        assert 'Account & Support' in html
        assert 'Check Booking by Code' in html
        assert 'My Bookings & History' in html
        assert '24/7 WhatsApp Concierge' in html
        assert 'data-close-sheet="bd-account-sheet"' in html
        assert 'data-open-sheet="bd-account-sheet"' in html
