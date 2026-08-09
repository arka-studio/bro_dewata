import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from app.models.product import RentalCategory, RentalCategoryCreateSchema, TransportDetail
from app.routes.admin_rental import _build_unit_doc, _prepare_unit


def test_rental_category_pydantic_schema_accepts_year_range():
    # Single year
    rc1 = RentalCategory(
        name="Standard 7-Seat",
        slug="standard-7-seat",
        year="2024"
    )
    assert rc1.year == "2024"

    # Year range
    rc2 = RentalCategory(
        name="Standard 7-Seat",
        slug="standard-7-seat",
        year="2022 - 2026"
    )
    assert rc2.year == "2022 - 2026"

    # None
    rc3 = RentalCategory(
        name="Standard 7-Seat",
        slug="standard-7-seat"
    )
    assert rc3.year is None


def test_rental_category_create_schema_accepts_year_range():
    schema = RentalCategoryCreateSchema(
        name="Standard 7-Seat",
        year="2022 - 2026"
    )
    assert schema.year == "2022 - 2026"


def test_transport_detail_accepts_year_range():
    td = TransportDetail(
        unit_type="MPV",
        year="2022 - 2026"
    )
    assert td.year == "2022 - 2026"


@pytest.mark.asyncio
async def test_build_unit_doc_preserves_year_range():
    form = {
        "name": "Standard 7-Seat",
        "slug": "standard-7-seat",
        "brand": "Toyota",
        "model": "Avanza",
        "year": "2022 - 2026",
        "unit_type": "mpv",
        "rental_type": "self_drive",
        "transmission": "automatic",
        "fuel": "petrol",
        "passenger_capacity": "7",
        "luggage_capacity": "3",
        "daily_price": "69",
        "deposit_amount": "100",
        "delivery_fee": "0",
        "min_days": "1",
        "currency": "USD",
        "documents_required": "International Driving Permit\nPassport",
        "terms": "Price excludes fuel",
        "unit_status": "available",
    }
    files = {"cover_image": None, "exterior_photos": [], "interior_photos": [], "gallery_images": []}
    
    mock_collection = MagicMock()
    mock_collection.find_one = AsyncMock(return_value=None)
    mock_find_cursor = MagicMock()
    mock_find_cursor.sort.return_value.to_list = AsyncMock(return_value=[])
    mock_collection.find.return_value = mock_find_cursor

    with patch("app.routes.admin_rental.get_collection", return_value=mock_collection):
        doc, slug = await _build_unit_doc(None, form, files)

    assert doc["year"] == "2022 - 2026"
    assert doc["transport"]["year"] == "2022 - 2026"


def test_prepare_unit_preserves_year_range():
    doc = {
        "name": "Standard 7-Seat",
        "slug": "standard-7-seat",
        "brand": "Toyota",
        "model": "Avanza",
        "year": "2022 - 2026",
        "transport": {
            "unit_type": "mpv",
            "year": "2022 - 2026"
        }
    }
    unit = _prepare_unit(doc, {})
    assert unit["year"] == "2022 - 2026"


def test_rental_category_insurance_fields_schema():
    rc = RentalCategory(
        name="SUV Premium",
        slug="suv-premium",
        is_insurance_included=True,
        insurance_daily_fee=5.0,
        insurance_coverage_notes="Full CDW with $100 excess"
    )
    assert rc.is_insurance_included is True
    assert rc.insurance_daily_fee == 5.0
    assert rc.insurance_coverage_notes == "Full CDW with $100 excess"


@pytest.mark.asyncio
async def test_build_unit_doc_saves_insurance_fields():
    form = {
        "name": "SUV Premium",
        "slug": "suv-premium",
        "is_insurance_included": "true",
        "insurance_daily_fee": "5.50",
        "insurance_coverage_notes": "Includes CDW with $100 max excess fee",
        "unit_status": "available",
    }
    files = {"cover_image": None, "exterior_photos": [], "interior_photos": [], "gallery_images": []}

    mock_collection = MagicMock()
    mock_collection.find_one = AsyncMock(return_value=None)
    mock_find_cursor = MagicMock()
    mock_find_cursor.sort.return_value.to_list = AsyncMock(return_value=[])
    mock_collection.find.return_value = mock_find_cursor

    with patch("app.routes.admin_rental.get_collection", return_value=mock_collection):
        doc, slug = await _build_unit_doc(None, form, files)

    assert doc["is_insurance_included"] is True
    assert doc["insurance_daily_fee"] == 5.5
    assert doc["insurance_coverage_notes"] == "Includes CDW with $100 max excess fee"
    assert doc["rental"]["is_insurance_included"] is True
    assert doc["rental"]["insurance_daily_fee"] == 5.5
    assert doc["rental"]["insurance_coverage_notes"] == "Includes CDW with $100 max excess fee"

