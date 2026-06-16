from __future__ import annotations

_EXCLUDED_HOME_CATEGORIES = {
    "swimming pool",
    "bed and breakfast",
    "parking lot",
    "spa",
    "library",
    "ferry service",
    "sports complex",
    "public bath",
    "lodging",
    "farmstay",
    "gift shop",
    "shopping mall",
    "sports school",
    "cosmetics store",
    "observation deck",
    "cemetery",
    "event venue",
    "lounge bar",
    "chocolate factory",
    "pet care",
    "visitor center",
    "guest house",
    "health",
    "massage spa",
    "association or organization",
    "transportation service",
    "tourist information center",
    "service",
    "wellness center",
    "store",
    "travel agency",
    "tour agency",
    "dog park",
    "pet store",
    "clothing store",
    "educational institution",
}


def category_key(value: str | None) -> str:
    if not value:
        return ""
    return " ".join(str(value).replace("_", " ").replace("-", " ").lower().split())


def is_excluded_home_category(value: str | None) -> bool:
    return category_key(value) in _EXCLUDED_HOME_CATEGORIES
