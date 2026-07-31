import pytest

from app.services.passenger_luggage_validation import (
    PassengerLuggageValidationError,
    validate_passenger_luggage,
)


@pytest.mark.parametrize(
    ("adults", "luggage", "expected"),
    [(2, 2, (2, 2)), (2, 0, (2, 0)), ("4", "3", (4, 3))],
)
def test_valid_passenger_luggage_values(adults, luggage, expected):
    assert validate_passenger_luggage(adults, luggage) == expected


@pytest.mark.parametrize(
    ("adults", "luggage"),
    [(2, 3), (0, 0), (2, -1), (2.5, 1), (2, 1.5), (True, 1)],
)
def test_invalid_passenger_luggage_values(adults, luggage):
    with pytest.raises(PassengerLuggageValidationError):
        validate_passenger_luggage(adults, luggage)
