from __future__ import annotations

from app.services import driver_assignment_service as _assignment_service


if not getattr(_assignment_service, "brod_driver_type_filter_patch_applied", False):
    _original_driver_query = _assignment_service._driver_query

    def _driver_query_with_unit(service_type: str) -> dict:
        query = _original_driver_query(service_type)
        driver_type_filter = {
            "$or": [
                {"driver_type": "with_unit"},
                {"driver_type": {"$exists": False}},  # legacy drivers created before driver_type existed
                {"driver_type": None},
            ]
        }
        existing_and = query.get("$and")
        if isinstance(existing_and, list):
            query["$and"] = [*existing_and, driver_type_filter]
        else:
            query["$and"] = [driver_type_filter]
        return query

    _assignment_service._driver_query = _driver_query_with_unit
    _assignment_service.brod_driver_type_filter_patch_applied = True
