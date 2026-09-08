"""Lightweight request classification for public traffic observability."""

from __future__ import annotations

import re


_GOOGLE_RE = re.compile(r"(?:googlebot|google-inspectiontool)", re.I)
_BING_RE = re.compile(r"(?:bingbot|adidxbot)", re.I)
_APPLE_RE = re.compile(r"(?:applebot)(?!-extended)", re.I)
_AI_RE = re.compile(
    r"(?:gptbot|chatgpt-user|oai-searchbot|claudebot|anthropic-ai|perplexitybot|bytespider|amazonbot|applebot-extended|meta-externalagent|facebookexternalhit)",
    re.I,
)
_SEO_RE = re.compile(
    r"(?:ahrefsbot|semrushbot|dotbot|mj12bot|petalbot|screaming frog|seokicks|sitebulb)",
    re.I,
)
_GENERIC_BOT_RE = re.compile(
    r"(?:bot|crawler|spider|slurp|headless|scrapy|python-requests|python-urllib|curl/|wget/|httpclient|libwww-perl|go-http-client)",
    re.I,
)


def classify_user_agent(user_agent: str | None) -> str:
    """Return a coarse traffic class based only on the User-Agent string."""
    ua = str(user_agent or "").strip()
    if not ua:
        return "UNKNOWN"
    if _GOOGLE_RE.search(ua):
        return "GOOGLEBOT"
    if _BING_RE.search(ua):
        return "BINGBOT"
    if _APPLE_RE.search(ua):
        return "APPLEBOT"
    if _AI_RE.search(ua):
        return "AI_CRAWLER"
    if _SEO_RE.search(ua):
        return "SEO_BOT"
    if _GENERIC_BOT_RE.search(ua):
        return "OTHER_BOT"
    return "HUMAN"
