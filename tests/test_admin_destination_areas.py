from pathlib import Path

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


def test_destination_area_templates_and_navigation_exist():
    list_template = Path("app/templates/admin/destination_areas/list.html").read_text(encoding="utf-8")
    form_template = Path("app/templates/admin/destination_areas/form.html").read_text(encoding="utf-8")
    admin_base = Path("app/templates/admin/layouts/admin_base.html").read_text(encoding="utf-8")
    routes_init = Path("app/routes/__init__.py").read_text(encoding="utf-8")

    assert "Create Area" in list_template
    assert 'enctype="multipart/form-data"' in form_template
    assert "Suggested from property address fields" in form_template
    assert 'href="/admin/destination-areas"' in admin_base
    assert "_admin_destination_areas.router.routes" in routes_init


def test_permanent_delete_requires_archive_and_no_property_assignments():
    source = Path("app/routes/admin_destination_areas.py").read_text(encoding="utf-8")

    assert 'area.get("is_archived") is not True' in source
    assert 'count_documents({"area_slug": area.get("slug")})' in source
    assert "Archive this area before deleting it permanently" in source
