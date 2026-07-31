from __future__ import annotations

from typing import Any


class PassengerLuggageValidationError(ValueError):
    pass


def _whole_number(value: Any) -> int:
    if isinstance(value, bool):
        raise PassengerLuggageValidationError(
            "Adults and luggage must be whole numbers."
        )
    if isinstance(value, float) and not value.is_integer():
        raise PassengerLuggageValidationError(
            "Adults and luggage must be whole numbers."
        )
    try:
        return int(value)
    except (TypeError, ValueError) as exc:
        raise PassengerLuggageValidationError(
            "Adults and luggage must be whole numbers."
        ) from exc


def validate_passenger_luggage(
    adults_value: Any,
    luggage_value: Any,
) -> tuple[int, int]:
    adults = _whole_number(adults_value)
    luggage = _whole_number(luggage_value)

    if adults < 1:
        raise PassengerLuggageValidationError("At least one adult is required.")
    if luggage < 0:
        raise PassengerLuggageValidationError("Luggage cannot be negative.")
    if luggage > adults:
        raise PassengerLuggageValidationError(
            "Luggage cannot exceed the number of passengers."
        )
    return adults, luggage
