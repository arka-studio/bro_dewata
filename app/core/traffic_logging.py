"""HTTP access logging with coarse bot/human classification."""

from __future__ import annotations

import logging
import sys
import time

from fastapi import Request

from app.core.traffic_classifier import classify_user_agent

logger = logging.getLogger("traffic")
logger.setLevel(logging.INFO)

if not logger.handlers:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)

logger.propagate = False


def _client_ip(request: Request) -> str:
    """Use the proxy client IP when present, otherwise the socket peer."""
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",", 1)[0].strip()
    real_ip = request.headers.get("x-real-ip", "").strip()
    if real_ip:
        return real_ip
    return request.client.host if request.client else "-"


def install_traffic_logging(app) -> None:
    """Install lightweight request logging once on the FastAPI app."""
    if getattr(app.state, "traffic_logging_installed", False):
        return

    @app.middleware("http")
    async def traffic_logging_middleware(request: Request, call_next):
        started = time.perf_counter()
        response = await call_next(request)
        elapsed_ms = (time.perf_counter() - started) * 1000

        user_agent = request.headers.get("user-agent", "")
        traffic_class = classify_user_agent(user_agent)
        referer = request.headers.get("referer", "-")
        logger.info(
            "[TRAFFIC] class=%s ip=%s method=%s path=%s status=%s duration_ms=%.1f referer=%s ua=%s",
            traffic_class,
            _client_ip(request),
            request.method,
            request.url.path,
            response.status_code,
            elapsed_ms,
            referer,
            user_agent or "-",
        )
        return response

    app.state.traffic_logging_installed = True
