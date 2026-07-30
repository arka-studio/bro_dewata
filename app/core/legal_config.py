"""Versioned public legal-document metadata for Bro Dewata."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class LegalDocumentConfig:
    key: str
    title: str
    version: str
    effective_date: str
    last_updated: str
    canonical_path: str
    locale: str = "en"


TERMS_AND_CONDITIONS = LegalDocumentConfig(
    key="terms_and_conditions",
    title="Terms and Conditions",
    version="2026.1",
    effective_date="July 30, 2026",
    last_updated="July 30, 2026",
    canonical_path="/terms-and-conditions",
)
