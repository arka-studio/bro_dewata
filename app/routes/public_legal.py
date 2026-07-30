"""Public legal pages and version metadata used by the web and driver app."""

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app.core.config import settings
from app.core.legal_config import TERMS_AND_CONDITIONS
from app.core.public_site_config import PUBLIC_SITE_CONFIG


router = APIRouter()
templates = Jinja2Templates(directory="app/templates")


def _public_base_url(request: Request) -> str:
    configured = str(settings.BASE_URL or "").strip().rstrip("/")
    return configured or str(request.base_url).rstrip("/")


def _terms_url(request: Request, *, anchor: str | None = None) -> str:
    url = f"{_public_base_url(request)}{TERMS_AND_CONDITIONS.canonical_path}"
    return f"{url}#{anchor}" if anchor else url


@router.get(
    TERMS_AND_CONDITIONS.canonical_path,
    response_class=HTMLResponse,
    name="terms_and_conditions_page",
    summary="Bro Dewata Terms and Conditions",
)
async def terms_and_conditions_page(request: Request):
    response = templates.TemplateResponse(
        "public/legal/terms_and_conditions.html",
        {
            "request": request,
            "document": TERMS_AND_CONDITIONS,
            "site": PUBLIC_SITE_CONFIG,
            "canonical_url": _terms_url(request),
        },
    )
    response.headers["Cache-Control"] = "public, max-age=3600"
    return response


@router.get(
    "/api/legal/terms/current",
    name="current_terms_metadata",
    summary="Return the current Bro Dewata terms version",
)
async def current_terms_metadata(request: Request):
    return {
        "document": TERMS_AND_CONDITIONS.key,
        "title": TERMS_AND_CONDITIONS.title,
        "version": TERMS_AND_CONDITIONS.version,
        "effective_date": TERMS_AND_CONDITIONS.effective_date,
        "last_updated": TERMS_AND_CONDITIONS.last_updated,
        "locale": TERMS_AND_CONDITIONS.locale,
        "url": _terms_url(request),
        "customer_url": _terms_url(request, anchor="customer-terms"),
        "driver_url": _terms_url(request, anchor="driver-terms"),
    }
