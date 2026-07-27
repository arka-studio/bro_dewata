from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.core.database import get_collection
from app.routes import admin_products


def _install_property_publication_sync() -> None:
    current = admin_products._update_item_from_payload
    if getattr(current, "_brodewata_property_publication_sync", False):
        return

    original = current

    async def update_item_with_publication_sync(
        request,
        source: str,
        slug: str,
    ) -> dict[str, Any]:
        updated = await original(request, source, slug)
        if source != "properties":
            return updated

        is_published = updated.get("is_published")
        if not isinstance(is_published, bool):
            return updated

        desired_status = "published" if is_published else "hidden"
        current_status = str(updated.get("status") or "").strip().lower()
        if current_status == desired_status:
            return updated

        now = datetime.now(timezone.utc)
        await get_collection("properties").update_one(
            {"slug": slug},
            {
                "$set": {
                    "status": desired_status,
                    "updated_at": now,
                }
            },
        )
        updated["status"] = desired_status
        updated["updated_at"] = now
        return updated

    setattr(
        update_item_with_publication_sync,
        "_brodewata_property_publication_sync",
        True,
    )
    admin_products._update_item_from_payload = update_item_with_publication_sync


_install_property_publication_sync()
