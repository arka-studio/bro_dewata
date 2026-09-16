from app.routes.public_nav_airport_transfer_patch import (
    NAV_MARKER,
    inject_airport_transfer_nav,
)


def test_injects_airport_transfer_into_desktop_and_mobile_nav():
    html = """
    <nav class="bd-desktop-nav">
      <a class="bd-nav-link" href="/">Home</a>
      <a class="bd-nav-link" href="/transportation">Transportation</a>
      <a class="bd-nav-link" href="/packages">Packages</a>
    </nav>
    <nav id="mobile-menu" class="bd-mobile-nav">
      <a class="bd-nav-link" href="/">Home</a>
      <a class="bd-nav-link" href="/transportation">Transportation</a>
      <a class="bd-nav-link" href="/packages">Packages</a>
    </nav>
    """

    result = inject_airport_transfer_nav(html)

    assert result.count('href="/transportation/airport-transfer"') == 2
    assert result.count("Airport Transfer") == 2
    assert result.count('href="/packages"') == 2
    assert NAV_MARKER in result


def test_preserves_active_packages_class():
    html = '<nav class="bd-desktop-nav"><a class="bd-nav-link active" href="/packages">Packages</a></nav>'

    result = inject_airport_transfer_nav(html)

    assert '<a class="bd-nav-link" href="/transportation/airport-transfer">Airport Transfer</a>' in result
    assert '<a class="bd-nav-link active" href="/packages">Packages</a>' in result


def test_is_idempotent():
    html = '<nav class="bd-desktop-nav"><a class="bd-nav-link" href="/packages">Packages</a></nav>'

    once = inject_airport_transfer_nav(html)
    twice = inject_airport_transfer_nav(once)

    assert twice == once
