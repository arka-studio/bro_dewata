"""Public-facing Bro Dewata brand and legal identity."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class PublicSiteConfig:
    brand_name: str
    brand_url: str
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
    brand_url="https://askgde.com",
    tagline="Your trusted local fixer for effortless discovery across the Island of Gods.",
    legal_company_name="PT BERSAMA BISA ADA",
    address_line_1="Jl. Griya Anyar No. 25B, Pemogan",
    address_line_2="Denpasar, Bali 80221, Indonesia",
    email="mybrodewata@gmail.com",
    whatsapp_display="+62 823-4062-3108",
    whatsapp_number="6282340623108",
    whatsapp_url="https://wa.me/6282340623108",
)
