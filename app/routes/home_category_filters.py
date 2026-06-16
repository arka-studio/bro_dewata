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


def category_value_variants(value: str | None) -> set[str]:
    key = category_key(value)
    if not key:
        return set()

    title = key.title()
    snake = key.replace(" ", "_")
    kebab = key.replace(" ", "-")

    return {
        key,
        title,
        snake,
        kebab,
        key.upper(),
        snake.upper(),
        kebab.upper(),
    }


def excluded_home_category_values() -> list[str]:
    values: set[str] = set()
    for category in _EXCLUDED_HOME_CATEGORIES:
        values.update(category_value_variants(category))
    return sorted(values)


def is_excluded_home_category(value: str | None) -> bool:
    return category_key(value) in _EXCLUDED_HOME_CATEGORIES
