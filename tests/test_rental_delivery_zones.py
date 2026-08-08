import pytest
import pytest_asyncio
from httpx import AsyncClient, ASGITransport

from app.main import app
from app.core.database import connect_to_mongo, close_mongo_connection
from app.services.rental_delivery_zone_service import (
    create_delivery_zone,
    delete_delivery_zone,
    get_delivery_zone,
    list_delivery_zones,
    match_delivery_zone,
    seed_default_delivery_zones,
    toggle_delivery_zone_status,
    update_delivery_zone,
)


@pytest_asyncio.fixture(autouse=True)
async def setup_db():
    await connect_to_mongo()
    yield
    await close_mongo_connection()


@pytest.mark.asyncio
async def test_seed_default_delivery_zones():
    zones = await seed_default_delivery_zones(force=True)
    assert len(zones) == 5
    codes = [z["zone_code"] for z in zones]
    assert "zone_1" in codes
    assert "zone_2" in codes
    assert "zone_3" in codes
    assert "zone_4" in codes
    assert "zone_5" in codes

    z1 = next(z for z in zones if z["zone_code"] == "zone_1")
    assert z1["delivery_fee"] == 0.0
    assert z1["minimum_rental_days"] == 1

    z3 = next(z for z in zones if z["zone_code"] == "zone_3")
    assert z3["delivery_fee"] == 20.0
    assert z3["minimum_rental_days"] == 2


@pytest.mark.asyncio
async def test_delivery_zone_crud_operations():
    # 1. Create
    new_zone = await create_delivery_zone(
        {
            "name": "Zone Test - West Coast",
            "zone_code": "zone_test_west",
            "coverage_areas": "Medewi, Pulukan, Pekutatan",
            "delivery_fee": 40.0,
            "minimum_rental_days": 4,
            "is_active": True,
        }
    )
    assert new_zone["_id"] is not None
    assert new_zone["delivery_fee"] == 40.0
    assert new_zone["minimum_rental_days"] == 4

    zone_id = new_zone["_id"]

    # 2. Get
    fetched = await get_delivery_zone(zone_id)
    assert fetched is not None
    assert fetched["name"] == "Zone Test - West Coast"

    # 3. Update
    updated = await update_delivery_zone(
        zone_id,
        {
            "delivery_fee": 45.0,
            "minimum_rental_days": 5,
        },
    )
    assert updated["delivery_fee"] == 45.0
    assert updated["minimum_rental_days"] == 5

    # 4. Toggle
    toggled = await toggle_delivery_zone_status(zone_id)
    assert toggled["is_active"] is False

    # 5. Delete
    deleted = await delete_delivery_zone(zone_id)
    assert deleted is True

    assert await get_delivery_zone(zone_id) is None


@pytest.mark.asyncio
async def test_match_delivery_zone_location():
    await seed_default_delivery_zones(force=True)

    # Test Airport / Seminyak -> Zone 1
    match1 = await match_delivery_zone("Seminyak Beach Resort, Bali")
    assert match1["matched"] is True
    assert match1["delivery_fee"] == 0.0
    assert match1["minimum_rental_days"] == 1

    # Test Ubud -> Zone 3 ($20, 2 days)
    match3 = await match_delivery_zone("Monkey Forest, Ubud, Gianyar")
    assert match3["matched"] is True
    assert match3["delivery_fee"] == 20.0
    assert match3["minimum_rental_days"] == 2

    # Test Lovina -> Zone 5 ($50, 5 days)
    match5 = await match_delivery_zone("Lovina Beach Hotel, Singaraja")
    assert match5["matched"] is True
    assert match5["delivery_fee"] == 50.0
    assert match5["minimum_rental_days"] == 5


@pytest.mark.asyncio
async def test_public_delivery_zone_apis():
    await seed_default_delivery_zones(force=True)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # GET /api/rental/delivery-zones
        res = await client.get("/api/rental/delivery-zones")
        assert res.status_code == 200
        payload = res.json()
        assert payload["ok"] is True
        assert len(payload["zones"]) >= 5

        # GET /api/rental/calculate-delivery-fee
        calc_res = await client.get(
            "/api/rental/calculate-delivery-fee",
            params={"pickup_location": "Airport (DPS)", "return_location": "Ubud"},
        )
        assert calc_res.status_code == 200
        calc_data = calc_res.json()
        assert calc_data["ok"] is True
        # Max fee between Airport ($0) and Ubud ($20) -> $20
        assert calc_data["delivery_fee"] == 20.0
        assert calc_data["minimum_rental_days"] == 2


@pytest.mark.asyncio
async def test_calculate_rental_pricing_with_matched_zone():
    from app.services.rental_availability_service import parse_rental_period
    from app.services.rental_pricing_service import calculate_rental_pricing
    await seed_default_delivery_zones(force=True)
    unit = {"name": "Test Avanza", "daily_price": 50, "min_days": 1, "delivery_fee": 0}
    period = parse_rental_period(start_date="2026-08-10", end_date="2026-08-11", start_time="10:00", end_time="10:00")

    # Pickup in Ubud -> Zone 3 ($20 fee, min 2 days)
    match = await match_delivery_zone("Monkey Forest, Ubud")
    pricing = calculate_rental_pricing(
        unit,
        period,
        delivery_fee=match["delivery_fee"],
        override_min_days=match["minimum_rental_days"],
    )
    assert pricing["effective_delivery_fee"] == 20.0 or pricing["delivery_fee"] == 20.0
    assert pricing["chargeable_days"] == 2


@pytest.mark.asyncio
async def test_admin_rental_zones_page_render():
    from app.core.auth import require_admin
    await seed_default_delivery_zones(force=True)
    app.dependency_overrides[require_admin] = lambda: {"name": "Test Admin", "email": "admin@brodewata.com"}
    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            res = await client.get("/admin/rental/zones")
            assert res.status_code == 200
            assert "Delivery Zones" in res.text
            assert "Zone 1" in res.text
    finally:
        app.dependency_overrides.pop(require_admin, None)

