from app.routes.public_home_seo_content_patch import SEO_CONTENT_MARKER, inject_homepage_seo_content


def test_homepage_seo_content_injects_navigation_and_content_once():
    html = '''<html><body><nav class="desktop-nav">
    <a class="nav-link" href="/">Home</a>
    <a class="nav-link" href="/transportation">Transportation</a>
    <a class="nav-link" href="/packages">Packages</a>
    </nav><main>Existing homepage</main></body></html>'''

    updated = inject_homepage_seo_content(html)

    assert updated.count('href="/transportation/airport-transfer"') >= 1
    assert SEO_CONTENT_MARKER in updated
    assert "Private Driver Bali" in updated
    assert "Bali Tour Packages" in updated
    assert updated.count(SEO_CONTENT_MARKER) == 1

    assert inject_homepage_seo_content(updated) == updated
