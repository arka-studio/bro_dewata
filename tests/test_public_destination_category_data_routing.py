from __future__ import annotations

import pytest
from starlette.testclient import TestClient
from unittest.mock import AsyncMock, patch

from app.main import app


@pytest.fixture
def client():
    return TestClient(app)


def test_destination_data_endpoint_routes_correctly(client):
    """Test that /destinations/{category_slug}/data calls progressive_category_data, returning JSON, not 404 HTML."""
    fake_cursor = AsyncMock()
    fake_cursor.to_list = AsyncMock(return_value=[])
    
    with patch("app.routes.public_destinations_progressive_patch.get_collection") as mock_get_col:
        mock_col = AsyncMock()
        mock_col.aggregate.return_value = fake_cursor
        mock_get_col.return_value = mock_col
        
        response = client.get("/destinations/food/data?offset=0&limit=9")
        assert response.status_code == 200
        assert response.headers.get("content-type", "").startswith("application/json")
        data = response.json()
        assert "destinations" in data
        assert "category_label" in data
        assert data["category_label"] == "Food"
        assert data["offset"] == 0
        assert data["limit"] == 9
        assert data["destinations"] == []


def test_destination_detail_endpoint_routes_correctly(client):
    """Test that /destinations/{category_slug}/{property_slug} still correctly hits the detail route."""
    with patch("app.routes.public_destination_image_variant_patch.get_collection") as mock_get_col_var, \
         patch("app.routes.public_destination_detail_gallery_patch.get_collection") as mock_get_col_gal:
        mock_col = AsyncMock()
        mock_col.find_one = AsyncMock(return_value=None)
        mock_get_col_var.return_value = mock_col
        mock_get_col_gal.return_value = mock_col
        
        # Non-existent slug returns 404 HTML from destination_detail
        response = client.get("/destinations/food/non-existent-place")
        assert response.status_code == 404
        assert "text/html" in response.headers.get("content-type", "")

