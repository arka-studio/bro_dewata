from app.core.public_footer_patch import (
    _footer_variant,
    _replace_public_footer,
    _should_rewrite_public_footer,
)


class _URL:
    def __init__(self, path: str):
        self.path = path


class _Request:
    def __init__(self, path: str):
        self.url = _URL(path)


def test_full_footer_replaces_legacy_footer():
    source = """
    <html><head></head><body>
      <main>Home</main>
      <footer class="footer"><a href="/admin/login">Admin</a></footer>
    </body></html>
    """

    rendered = _replace_public_footer(source, _Request("/"))

    assert rendered.count("data-site-footer") == 1
    assert 'data-footer-variant="full"' in rendered
    assert "PT BERSAMA BISA ADA" in rendered
    assert "Jl. Kubu Anyar No. 25B" in rendered
    assert "mybrodewata@gmail.com" in rendered
    assert "https://wa.me/6281931847396" in rendered
    assert "/admin/login" not in rendered
    assert "/static/css/site-footer.css?v=1" in rendered


def test_payment_page_gets_minimal_footer():
    source = "<html><head></head><body><main>Payment</main></body></html>"

    rendered = _replace_public_footer(source, _Request("/payments/PAY-001"))

    assert rendered.count("data-site-footer") == 1
    assert 'data-footer-variant="minimal"' in rendered


def test_auth_footer_is_embedded_in_auth_card():
    source = """
    <html><head></head><body class="auth-page">
      <section class="auth-card">
        <div class="auth-footer"><a href="/register">Register</a></div>
      </section>
    </body></html>
    """

    rendered = _replace_public_footer(source, _Request("/login"))

    assert rendered.count("data-site-footer") == 1
    assert 'data-footer-variant="auth"' in rendered
    assert rendered.index("auth-footer") < rendered.index("data-site-footer")


def test_footer_variant_selection():
    assert _footer_variant("/") == "full"
    assert _footer_variant("/packages/custom") == "full"
    assert _footer_variant("/packages/uluwatu-sunset") == "compact"
    assert _footer_variant("/transportation/rental/avanza") == "compact"
    assert _footer_variant("/bookings/abc/payment-method") == "minimal"
    assert _footer_variant("/driver/register") == "minimal"
    assert _footer_variant("/forgot-password") == "auth"


def test_internal_and_non_html_responses_are_excluded():
    assert not _should_rewrite_public_footer(_Request("/admin/dashboard"), "text/html")
    assert not _should_rewrite_public_footer(_Request("/api/payments"), "text/html")
    assert not _should_rewrite_public_footer(_Request("/driver/dashboard"), "text/html")
    assert not _should_rewrite_public_footer(_Request("/"), "application/json")
    assert _should_rewrite_public_footer(_Request("/driver/register"), "text/html")
