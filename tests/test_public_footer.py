import fastapi
from fastapi.testclient import TestClient
from starlette.responses import HTMLResponse

from app.core.public_footer_patch import (
    _footer_variant,
    _is_full_html_document,
    _promote_public_footer_middleware,
    _public_footer_middleware,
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
    assert "Jl. Griya Anyar No. 25B" in rendered
    assert "mybrodewata@gmail.com" in rendered
    assert "https://wa.me/6282340623108" in rendered
    assert "+62 823-4062-3108" in rendered
    assert 'href="https://askgde.com"' in rendered
    assert '>Bro Dewata</a> is a brand operated by' in rendered
    assert 'href="/terms-and-conditions"' in rendered
    assert "/admin/login" not in rendered
    assert "/static/css/site-footer.css?v=1" in rendered


def test_component_footer_and_following_sections_are_preserved():
    source = """
    <html><head></head><body>
      <main>
        <section id="hero">Hero section</section>
        <article class="product-card">
          <p>Product details</p>
          <footer class="product-card__footer">Book this product</footer>
        </article>
        <section id="reviews">Customer reviews</section>
        <section id="faq">Frequently asked questions</section>
      </main>
      <footer class="footer"><a href="/admin/login">Legacy site footer</a></footer>
    </body></html>
    """

    rendered = _replace_public_footer(source, _Request("/"))

    assert "Hero section" in rendered
    assert "Product details" in rendered
    assert "Book this product" in rendered
    assert "Customer reviews" in rendered
    assert "Frequently asked questions" in rendered
    assert rendered.count("product-card__footer") == 1
    assert rendered.count("data-site-footer") == 1
    assert "Legacy site footer" not in rendered


def test_html_document_detection_rejects_progressive_fragments():
    assert _is_full_html_document("<html><head></head><body>Page</body></html>")
    assert not _is_full_html_document('<section data-home-section="destinations">Cards</section>')
    assert not _is_full_html_document("<div>Partial response</div>")


def test_home_section_fragment_is_returned_unchanged():
    app = fastapi.FastAPI()
    fragment = '<section data-home-section="destinations"><h2>Popular Destinations</h2></section>'

    @app.get("/home/sections/destinations", response_class=HTMLResponse)
    async def home_section():
        return HTMLResponse(fragment)

    with TestClient(app) as client:
        response = client.get(
            "/home/sections/destinations",
            headers={"X-Requested-With": "fetch", "Accept": "text/html"},
        )

    assert response.status_code == 200
    assert response.text == fragment
    assert "data-site-footer" not in response.text
    assert "site-footer.css" not in response.text


def test_payment_page_gets_minimal_footer():
    source = "<html><head></head><body><main>Payment</main></body></html>"

    rendered = _replace_public_footer(source, _Request("/payments/PAY-001"))

    assert rendered.count("data-site-footer") == 1
    assert 'data-footer-variant="minimal"' in rendered
    assert 'href="/terms-and-conditions"' in rendered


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
    assert 'href="https://askgde.com"' in rendered
    assert 'href="/terms-and-conditions"' in rendered
    assert rendered.index("auth-footer") < rendered.index("data-site-footer")


def test_footer_variant_selection():
    assert _footer_variant("/") == "full"
    assert _footer_variant("/terms-and-conditions") == "full"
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


def test_footer_middleware_is_promoted_above_later_middleware():
    app = fastapi.FastAPI()

    @app.middleware("http")
    async def later_middleware(request, call_next):
        return await call_next(request)

    _promote_public_footer_middleware(app)

    first_dispatch = app.user_middleware[0].kwargs.get("dispatch")
    assert first_dispatch is _public_footer_middleware


def test_direct_profile_response_still_gets_shared_footer():
    app = fastapi.FastAPI()

    @app.middleware("http")
    async def direct_profile_response(request, call_next):
        if request.url.path == "/account/profile":
            return HTMLResponse("<html><head></head><body><main>Profile</main></body></html>")
        return await call_next(request)

    with TestClient(app) as client:
        response = client.get("/account/profile")

    assert response.status_code == 200
    assert response.text.count("data-site-footer") == 1
    assert 'data-footer-variant="minimal"' in response.text
    assert "PT BERSAMA BISA ADA" in response.text
