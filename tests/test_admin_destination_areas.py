from pathlib import Path

import pytest
from fastapi import HTTPException

from app.routes import admin_destination_area_ai as area_ai
from app.routes import admin_destination_area_assignment as assignment
from app.routes import admin_destination_areas as areas


def test_destination_area_slugify_and_alias_normalization():
    assert areas._slugify("  Nusa Penida & Lembongan  ") == "nusa-penida-lembongan"
    assert areas._slugify("Tegallalang Café") == "tegallalang-cafe"
    assert areas._split_aliases("Ubud\nKedewatan, ubud; Campuhan\n") == [
        "Ubud",
        "Kedewatan",
        "Campuhan",
    ]


def test_destination_area_serialization_has_safe_defaults():
    result = areas._serialize_area(
        {
            "name": "Ubud",
            "slug": "ubud",
            "aliases": None,
            "display_order": "3",
            "is_published": True,
        }
    )

    assert result["name"] == "Ubud"
    assert result["slug"] == "ubud"
    assert result["aliases"] == []
    assert result["display_order"] == 3
    assert result["is_published"] is True
    assert result["is_archived"] is False
    assert result["image_url"] == ""


def test_destination_area_router_exposes_crud_and_archive_routes():
    route_methods = {
        (route.path, method)
        for route in areas.router.routes
        for method in (getattr(route, "methods", None) or set())
    }

    expected = {
        ("/admin/destination-areas", "GET"),
        ("/admin/destination-areas/new", "GET"),
        ("/admin/destination-areas/new", "POST"),
        ("/admin/destination-areas/{identifier}/edit", "GET"),
        ("/admin/destination-areas/{identifier}/edit", "POST"),
        ("/admin/destination-areas/{identifier}/archive", "POST"),
        ("/admin/destination-areas/{identifier}/restore", "POST"),
        ("/admin/destination-areas/{identifier}/delete", "POST"),
    }

    assert expected <= route_methods


def test_destination_area_ai_router_and_payload_require_complete_area_data():
    route_methods = {
        (route.path, method)
        for route in area_ai.router.routes
        for method in (getattr(route, "methods", None) or set())
    }
    assert ("/admin/destination-areas/generate-content", "POST") in route_methods

    valid = area_ai._validate_generation_payload(
        {
            "name": "Ubud",
            "slug": "ubud",
            "aliases": ["Ubud", "Kedewatan", "ubud"],
            "has_image": True,
        }
    )
    assert valid == {"name": "Ubud", "slug": "ubud", "aliases": ["Ubud", "Kedewatan"]}

    with pytest.raises(HTTPException) as exc_info:
        area_ai._validate_generation_payload(
            {"name": "Ubud", "slug": "ubud", "aliases": [], "has_image": False}
        )
    assert exc_info.value.status_code == 400
    assert "address alias" in str(exc_info.value.detail)
    assert "cover image" in str(exc_info.value.detail)


def test_destination_area_ai_parser_returns_plain_bounded_copy():
    parsed = area_ai._parse_generated_payload(
        {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {
                                "text": '{"short_description":"Discover Ubud and its surrounding villages through culture, nature, dining, and wellness experiences.","seo_title":"Ubud Destinations | Bro Dewata","seo_description":"Explore Ubud and its surrounding villages through curated cultural, nature, dining, and wellness destinations with Bro Dewata."}'
                            }
                        ]
                    }
                }
            ]
        }
    )

    assert parsed["short_description"].startswith("Discover Ubud")
    assert parsed["seo_title"] == "Ubud Destinations | Bro Dewata"
    assert "<" not in parsed["seo_description"]
    assert len(parsed["short_description"]) <= area_ai.SHORT_DESCRIPTION_MAX
    assert len(parsed["seo_title"]) <= area_ai.SEO_TITLE_MAX
    assert len(parsed["seo_description"]) <= area_ai.SEO_DESCRIPTION_MAX


def test_area_assignment_ignores_broad_aliases_and_matches_specific_locations():
    area = {
        "aliases": [
            "Kabupaten Gianyar",
            "Gianyar Regency",
            "Ubud",
            "Campuhan",
            "Bali",
        ]
    }
    assert assignment._usable_aliases(area) == ["Ubud", "Campuhan"]

    exact = assignment._match_alias_in_property(
        {"alamat": {"kecamatan": "Ubud"}},
        ["Ubud", "Campuhan"],
    )
    assert exact == {
        "alias": "Ubud",
        "field": "alamat.kecamatan",
        "value": "Ubud",
        "match_type": "exact",
    }

    whole_word = assignment._match_alias_in_property(
        {"alamat": {"alamat_lengkap": "Jl. Raya Campuhan, Ubud, Bali"}},
        ["Campuhan"],
    )
    assert whole_word["alias"] == "Campuhan"
    assert whole_word["match_type"] == "whole_word"


def test_area_assignment_evaluates_safe_conflict_other_area_and_manual_lock():
    aliases_by_area = {
        "ubud": ["Ubud", "Campuhan"],
        "canggu": ["Berawa"],
    }

    safe = assignment._evaluate_property(
        {"_id": "1", "nama_tempat": "Ubud Palace", "alamat": {"kecamatan": "Ubud"}},
        area_slug="ubud",
        aliases_by_area=aliases_by_area,
    )
    assert safe["status"] == "safe"
    assert safe["selectable"] is True

    conflict = assignment._evaluate_property(
        {
            "_id": "2",
            "nama_tempat": "Boundary Place",
            "alamat": {"alamat_lengkap": "Ubud Berawa, Bali"},
        },
        area_slug="ubud",
        aliases_by_area=aliases_by_area,
    )
    assert conflict["status"] == "conflict"
    assert conflict["selectable"] is False
    assert conflict["conflict_slugs"] == ["canggu"]

    other_area = assignment._evaluate_property(
        {
            "_id": "3",
            "nama_tempat": "Assigned Elsewhere",
            "alamat": {"kecamatan": "Ubud"},
            "area_slug": "canggu",
        },
        area_slug="ubud",
        aliases_by_area=aliases_by_area,
    )
    assert other_area["status"] == "assigned_other"
    assert other_area["selectable"] is False

    locked = assignment._evaluate_property(
        {
            "_id": "4",
            "nama_tempat": "Locked Place",
            "alamat": {"kecamatan": "Ubud"},
            "area_assignment": {"locked": True},
        },
        area_slug="ubud",
        aliases_by_area=aliases_by_area,
    )
    assert locked["status"] == "locked"
    assert locked["selectable"] is False


def test_destination_area_assignment_routes_and_templates_are_registered():
    route_methods = {
        (route.path, method)
        for route in assignment.router.routes
        for method in (getattr(route, "methods", None) or set())
    }
    assert ("/admin/destination-areas/{identifier}/properties", "GET") in route_methods
    assert ("/admin/destination-areas/{identifier}/assign", "POST") in route_methods

    list_template = Path("app/templates/admin/destination_areas/list.html").read_text(encoding="utf-8")
    preview_template = Path("app/templates/admin/destination_areas/properties.html").read_text(encoding="utf-8")
    routes_init = Path("app/routes/__init__.py").read_text(encoding="utf-8")

    assert "/properties" in list_template
    assert "Preview and assign properties" in list_template
    assert "Assign Selected to" in preview_template
    assert "Only safe, currently unassigned properties" in preview_template
    assert "_admin_destination_area_assignment.router.routes" in routes_init


def test_destination_area_templates_and_navigation_exist():
    list_template = Path("app/templates/admin/destination_areas/list.html").read_text(encoding="utf-8")
    form_template = Path("app/templates/admin/destination_areas/form.html").read_text(encoding="utf-8")
    admin_base = Path("app/templates/admin/layouts/admin_base.html").read_text(encoding="utf-8")
    routes_init = Path("app/routes/__init__.py").read_text(encoding="utf-8")

    assert "Create Area" in list_template
    assert 'enctype="multipart/form-data"' in form_template
    assert "Suggested from property address fields" in form_template
    assert 'id="generate-area-content"' in form_template
    assert "/admin/destination-areas/generate-content" in form_template
    assert "Fill missing fields only" in form_template
    assert "The image file is not sent to AI" in form_template
    assert 'href="/admin/destination-areas"' in admin_base
    assert "_admin_destination_area_ai.router.routes" in routes_init
    assert "_admin_destination_area_assignment.router.routes" in routes_init
    assert "_admin_destination_areas.router.routes" in routes_init


def test_destination_area_ai_is_draft_only_and_does_not_write_to_database():
    source = Path("app/routes/admin_destination_area_ai.py").read_text(encoding="utf-8")

    assert 'responseMimeType": "application/json"' in source
    assert "Do not invent destination counts" in source
    assert "get_collection(" not in source
    assert "update_one(" not in source
    assert "insert_one(" not in source


def test_area_assignment_revalidates_safe_state_before_writing():
    source = Path("app/routes/admin_destination_area_assignment.py").read_text(encoding="utf-8")

    assert "evaluation = _evaluate_property" in source
    assert 'not evaluation.get("selectable")' in source
    assert '"area_assignment.locked": {"$ne": True}' in source
    assert '{"area_slug": {"$in": [None, ""]}}' in source
    assert '"source": "alias"' in source
    assert '"needs_review": False' in source


def test_permanent_delete_requires_archive_and_no_property_assignments():
    source = Path("app/routes/admin_destination_areas.py").read_text(encoding="utf-8")

    assert 'area.get("is_archived") is not True' in source
    assert 'count_documents({"area_slug": area.get("slug")})' in source
    assert "Archive this area before deleting it permanently" in source
