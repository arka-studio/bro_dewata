from __future__ import annotations

from app.routes import admin_driver_pages as pages


def _base_form(**overrides):
    data = {
        "name": "Driver Test",
        "email": "driver@example.com",
        "phone": "628123456789",
        "password": None,
        "status": "pending",
        "verification_status": "pending",
        "onboarding_status": "in_progress",
        "photo_url": "https://cdn.example.com/avatar.jpg",
        "address": "Denpasar",
        "emergency_contact": "Nur - 628111",
        "vehicle_type": "MPV",
        "brand": "Toyota",
        "model": "Avanza",
        "color": "Black",
        "year": "2023",
        "plate_number": "dk 1234 xx",
        "tier_id": "standard",
        "max_pax": "4",
        "max_luggage": "2",
        "airport_transfer": "true",
        "private_drop_off": "true",
    }
    data.update(overrides)
    return data


def test_admin_approved_status_sets_all_driver_online_guard_fields():
    doc = pages._driver_doc_from_form(**_base_form(status="approved"))

    assert doc["status"] == "approved"
    assert doc["verification_status"] == "approved"
    assert doc["onboarding_status"] == "approved"
    assert doc["is_active"] is True
    assert doc["is_online"] is False
    assert doc["vehicle"]["status"] == "approved"
    assert doc["vehicle"]["plate_number"] == "DK 1234 XX"
    assert doc["vehicle"]["services"] == {"airport_transfer": True, "private_drop_off": True}


def test_admin_rejected_status_blocks_driver_online():
    doc = pages._driver_doc_from_form(
        **_base_form(
            status="rejected",
            verification_status="approved",
            onboarding_status="approved",
        )
    )

    assert doc["status"] == "rejected"
    assert doc["verification_status"] == "rejected"
    assert doc["onboarding_status"] == "rejected"
    assert doc["is_active"] is False
    assert doc["is_online"] is False
    assert doc["vehicle"]["status"] == "rejected"


def test_admin_pending_can_preserve_submitted_onboarding_status():
    doc = pages._driver_doc_from_form(
        **_base_form(
            status="pending",
            verification_status="pending",
            onboarding_status="submitted",
        )
    )

    assert doc["status"] == "pending"
    assert doc["verification_status"] == "pending"
    assert doc["onboarding_status"] == "submitted"
    assert doc["is_active"] is False
    assert doc["vehicle"]["status"] == "pending"


def test_ready_for_online_requires_all_approval_fields():
    assert pages._driver_ready_for_online(
        {
            "status": "approved",
            "verification_status": "approved",
            "onboarding_status": "approved",
            "is_active": True,
        }
    ) is True

    assert pages._driver_ready_for_online(
        {
            "status": "approved",
            "verification_status": "approved",
            "onboarding_status": "submitted",
            "is_active": True,
        }
    ) is False
