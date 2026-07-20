from __future__ import annotations

from app.routes import public_package_routes
from app.services.packages_structured_data_service import build_packages_structured_data


def _complete_packages_json_ld(cards: list[dict]) -> str:
    return build_packages_structured_data(
        cards,
        title=public_package_routes.PACKAGES_PAGE_TITLE,
        description=public_package_routes.PACKAGES_PAGE_DESCRIPTION,
    )


# The existing /packages route already injects exactly one JSON-LD script in
# <head>. Replace only its builder so all visual markup and route behavior stay
# unchanged.
public_package_routes._packages_json_ld = _complete_packages_json_ld
