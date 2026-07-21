import asyncio
import json
import re
from pathlib import Path

from starlette.requests import Request

from app import _replace_public_nav
from app.core.public_footer_patch import _replace_public_footer
from app.routes import public_why_choose


ROOT = Path(__file__).resolve().parents[1]


def _request(path: str = public_why_choose.PAGE_PATH) -> Request:
    return Request(
        {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "GET",
            "scheme": "https",
            "path": path,
            "raw_path": path.encode("utf-8"),
            "query_string": b"",
            "headers": [],
            "client": ("testclient", 50000),
            "server": ("brodewata.com", 443),
        }
    )


def _json_ld_from_html(html: str) -> dict:
    match = re.search(
        r'<script type="application/ld\+json">\s*(.*?)\s*</script>',
        html,
        flags=re.DOTALL,
    )
    assert match, "JSON-LD script was not rendered"
    return json.loads(match.group(1))


def _by_id(payload: dict, entity_id: str) -> dict:
    return next(node for node in payload["@graph"] if node.get("@id") == entity_id)


def test_why_choose_json_ld_uses_about_page_business_pillars_and_synced_faq():
    payload = public_why_choose._build_json_ld("https://brodewata.com")
    graph = payload["@graph"]
    graph_types = {
        node_type
        for node in graph
        for node_type in (
            node["@type"] if isinstance(node["@type"], list) else [node["@type"]]
        )
    }

    assert {
        "ImageObject",
        "TravelAgency",
        "WebSite",
        "AboutPage",
        "ItemList",
        "BreadcrumbList",
        "FAQPage",
    } <= graph_types
    assert "Article" not in graph_types
    assert "LocalBusiness" not in graph_types

    home_url = "https://brodewata.com/"
    page_url = "https://brodewata.com/why-choose-bro-dewata"
    organization = _by_id(payload, f"{home_url}#organization")
    logo = _by_id(payload, f"{home_url}#logo")
    website = _by_id(payload, f"{home_url}#website")
    webpage = _by_id(payload, f"{page_url}#webpage")
    pillars = _by_id(payload, f"{page_url}#pillars")
    breadcrumb = _by_id(payload, f"{page_url}#breadcrumb")
    faq_page = _by_id(payload, f"{page_url}#faq")

    assert organization["@type"] == "TravelAgency"
    assert organization["name"] == "Bro Dewata"
    assert organization["legalName"] == "PT BERSAMA BISA ADA"
    assert organization["telephone"] == "+6282340623108"
    assert organization["email"] == "mybrodewata@gmail.com"
    assert organization["currenciesAccepted"] == "IDR"
    assert "priceRange" not in organization
    assert organization["logo"] == {"@id": logo["@id"]}
    assert organization["address"] == {
        "@type": "PostalAddress",
        "streetAddress": "Jl. Griya Anyar No. 25B, Pemogan",
        "addressLocality": "Denpasar",
        "addressRegion": "Bali",
        "postalCode": "80221",
        "addressCountry": "ID",
    }
    assert logo["url"] == (
        "https://brodewata.com/static/uploads/logos/LOGO%20VERTIKAL.webp"
    )

    assert website["publisher"] == {"@id": organization["@id"]}
    assert webpage["@type"] == "AboutPage"
    assert webpage["url"] == page_url
    assert webpage["isPartOf"] == {"@id": website["@id"]}
    assert webpage["publisher"] == {"@id": organization["@id"]}
    assert webpage["about"] == {"@id": organization["@id"]}
    assert webpage["mainEntity"] == {"@id": organization["@id"]}
    assert webpage["breadcrumb"] == {"@id": breadcrumb["@id"]}
    assert webpage["hasPart"] == [
        {"@id": pillars["@id"]},
        {"@id": faq_page["@id"]},
    ]

    assert pillars["numberOfItems"] == len(public_why_choose.PILLAR_ITEMS)
    assert [
        item["item"]["name"] for item in pillars["itemListElement"]
    ] == [item["name"] for item in public_why_choose.PILLAR_ITEMS]
    assert [
        item["item"]["url"] for item in pillars["itemListElement"]
    ] == [
        f"{page_url}#{item['url_fragment']}"
        for item in public_why_choose.PILLAR_ITEMS
    ]

    assert len(faq_page["mainEntity"]) == len(public_why_choose.FAQ_ITEMS)
    assert [item["name"] for item in faq_page["mainEntity"]] == [
        item["question"] for item in public_why_choose.FAQ_ITEMS
    ]
    assert faq_page["url"] == f"{page_url}#frequently-asked-questions"

    assert [item["name"] for item in breadcrumb["itemListElement"]] == [
        "Home",
        "Why Choose Bro Dewata",
    ]


def test_why_choose_template_renders_metadata_content_and_shared_chrome(monkeypatch):
    monkeypatch.setattr(
        public_why_choose,
        "_normalized_base_url",
        lambda: "https://brodewata.com",
    )
    request = _request()
    response = asyncio.run(public_why_choose.why_choose_bro_dewata(request))
    html = response.body.decode("utf-8")

    assert response.status_code == 200
    assert '<h1 id="why-page-title"' in html
    assert '<link rel="canonical" href="https://brodewata.com/why-choose-bro-dewata">' in html
    assert html.count('<details class="why-faq-item">') == len(public_why_choose.FAQ_ITEMS)
    assert '<header class="site-header"></header>' in html
    assert '<footer class="footer"></footer>' in html
    assert "/static/css/why-choose.css?v=2" in html

    json_ld = _json_ld_from_html(html)
    assert json_ld["@context"] == "https://schema.org"
    webpage = _by_id(
        json_ld,
        "https://brodewata.com/why-choose-bro-dewata#webpage",
    )
    assert webpage["@type"] == "AboutPage"

    with_nav = _replace_public_nav(html, request, None)
    rendered = _replace_public_footer(with_nav, request)

    assert "bd-public-header" in rendered
    assert "BRO_DEWATA_CUSTOMER_AUTH" in rendered
    assert 'href="/transportation"' in rendered
    assert 'href="/packages"' in rendered
    assert rendered.count("data-site-footer") == 1
    assert 'data-footer-variant="full"' in rendered
    assert "PT BERSAMA BISA ADA" in rendered
    assert '<header class="site-header"></header>' not in rendered
    assert '<footer class="footer"></footer>' not in rendered


def test_why_choose_avoids_heavy_render_blocking_font_and_css_requests(monkeypatch):
    monkeypatch.setattr(
        public_why_choose,
        "_normalized_base_url",
        lambda: "https://brodewata.com",
    )
    response = asyncio.run(public_why_choose.why_choose_bro_dewata(_request()))
    html = response.body.decode("utf-8")

    assert 'id="why-critical-css"' in html
    assert "family=Inter" not in html
    assert "icon_names=add,arrow_forward,check_circle" in html
    assert "Material+Symbols+Outlined:wght,FILL@100..700,0..1" not in html
    assert 'href="/static/css/why-choose.css?v=2" media="print"' in html
    assert 'href="/static/css/site-footer.css?v=1" media="print"' in html


def test_homepage_why_choose_section_is_a_safe_new_tab_link():
    home_template = (ROOT / "app/templates/public/home.html").read_text(encoding="utf-8")

    assert 'class="why-section-link"' in home_template
    assert 'href="/why-choose-bro-dewata"' in home_template
    assert 'target="_blank"' in home_template
    assert 'rel="noopener noreferrer"' in home_template
    assert "Read why travelers choose Bro Dewata. Opens in a new tab." in home_template
    assert "open_in_new" in home_template


def test_why_choose_route_is_registered_once():
    matches = [
        route
        for route in public_why_choose.router.routes
        if getattr(route, "path", None) == public_why_choose.PAGE_PATH
        and "GET" in (getattr(route, "methods", set()) or set())
    ]
    assert len(matches) == 1
