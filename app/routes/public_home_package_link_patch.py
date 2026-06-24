"""Patch homepage package cards to link to package detail pages.

The package cards on the progressive homepage previously reused the product
category URL. Curated packages must open their own package detail URL.
"""

from __future__ import annotations

from typing import Any

from app.core.database import get_collection
from app.routes import public_home_fast_patch as home


async def _load_packages_with_detail_links(limit: int = 4) -> list[dict[str, Any]]:
    async def query() -> list[dict[str, Any]]:
        cursor = (
            get_collection("packages")
            .find(
                {"is_published": {"$ne": False}, "is_route_valid": True},
                {
                    "name": 1,
                    "slug": 1,
                    "category_id": 1,
                    "package_area": 1,
                    "experience_theme": 1,
                    "cover_url": 1,
                    "pricing": 1,
                    "pricing_preview": 1,
                },
            )
            .sort("updated_at", -1)
            .limit(limit)
        )
        return await cursor.to_list(length=limit)

    package_docs = await home._with_timeout(query(), "home.packages.detail_links", [])
    packages: list[dict[str, Any]] = []

    for package in package_docs:
        slug = package.get("slug")
        pricing = package.get("pricing") or {}
        preview = package.get("pricing_preview") or {}
        currency = pricing.get("currency") or preview.get("currency") or "IDR"
        price = (
            pricing.get("amount")
            or preview.get("estimated_total_for_2_adult")
            or preview.get("estimated_total_2_adults")
            or preview.get("unit_total")
        )

        packages.append(
            {
                "name": package.get("name") or "Curated Package",
                "slug": slug,
                "category": home._label(package.get("category_id"), "Package"),
                "location": home._label(package.get("experience_theme") or package.get("package_area"), "Bali"),
                "image": home._image_url(package.get("cover_url")),
                "currency": currency,
                "price": price,
                "href": f"/packages/{slug}" if slug else "/packages",
            }
        )

    return packages


home._load_packages = _load_packages_with_detail_links
