"""Public-facing Bro Dewata brand and legal identity."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class PublicSiteConfig:
    brand_name: str
    tagline: str
    legal_company_name: str
    address_line_1: str
    address_line_2: str
    email: str
    whatsapp_display: str
    whatsapp_number: str
    whatsapp_url: str


PUBLIC_SITE_CONFIG = PublicSiteConfig(
    brand_name="Bro Dewata",
    tagline="Your trusted local fixer for effortless discovery across the Island of Gods.",
    legal_company_name="PT BERSAMA BISA ADA",
    address_line_1="Jl. Kubu Anyar No. 25B, Pemogan",
    address_line_2="Denpasar, Bali 80221, Indonesia",
    email="mybrodewata@gmail.com",
    whatsapp_display="+62 819-3184-7396",
    whatsapp_number="6281931847396",
    whatsapp_url="https://wa.me/6281931847396",
)
