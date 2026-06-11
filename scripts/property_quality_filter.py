"""MongoDB query helper for filtering property quality before enrichment."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

DEFAULT_MIN_RATING = 4.0
DEFAULT_MIN_REVIEWS = 30


def add_property_quality_filter(
    query: dict[str, Any],
    min_rating: float = DEFAULT_MIN_RATING,
    min_reviews: int = DEFAULT_MIN_REVIEWS,
) -> dict[str, Any]:
    """Return a query that requires minimum rating and review count.

    The property collection may store Google Maps quality fields in either:
    - root fields: rating, user_ratings_total
    - source fields: source.rating, source.user_ratings_total

    This helper accepts either location, while still preserving the caller's
    existing filters such as missing images, status, slug, or retry status.
    """
    quality_filter = {
        "$and": [
            {
                "$or": [
                    {"rating": {"$gte": float(min_rating)}},
                    {"source.rating": {"$gte": float(min_rating)}},
                ]
            },
            {
                "$or": [
                    {"user_ratings_total": {"$gte": int(min_reviews)}},
                    {"source.user_ratings_total": {"$gte": int(min_reviews)}},
                ]
            },
        ]
    }

    if not query:
        return quality_filter

    merged = deepcopy(query)
    existing_and = merged.pop("$and", [])
    if not isinstance(existing_and, list):
        existing_and = [existing_and]

    return {
        "$and": [
            merged,
            *existing_and,
            *quality_filter["$and"],
        ]
    }
