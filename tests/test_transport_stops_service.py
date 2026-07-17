from app.services.transport_stops_service import (
    NGURAH_RAI_AIRPORT_LAT,
    NGURAH_RAI_AIRPORT_LNG,
    NGURAH_RAI_AIRPORT_PLACE_ID,
    route_points_from_booking,
)


def test_route_points_normalize_airport_locked_from_request_details():
    booking = {
        "request_details": {
            "pickup_place_id": "airport_locked",
            "pickup_name": "I Gusti Ngurah Rai International Airport (DPS Airport, Bali)",
            "destination_place_id": "dest-place-id",
            "destination_name": "Sanur Harbour",
            "destination_address": "Sanur, Bali",
        },
        "selected_stops": [
            {
                "place_id": "stop-place-id",
                "name": "ATM BCA",
                "lat": -8.7169704,
                "lng": 115.2136007,
            }
        ],
    }

    route_points = route_points_from_booking(booking)

    assert route_points[0]["type"] == "pickup"
    assert route_points[0]["place_id"] == NGURAH_RAI_AIRPORT_PLACE_ID
    assert route_points[0]["lat"] == NGURAH_RAI_AIRPORT_LAT
    assert route_points[0]["lng"] == NGURAH_RAI_AIRPORT_LNG
    assert route_points[1]["type"] == "stop"
    assert route_points[1]["place_id"] == "stop-place-id"
    assert route_points[2]["type"] == "dropoff"
    assert route_points[2]["place_id"] == "dest-place-id"


def test_route_points_keep_real_place_id_when_not_airport_locked():
    booking = {
        "route": {
            "pickup": {
                "place_id": "real-pickup-place-id",
                "name": "Hotel Pickup",
                "lat": -8.7,
                "lng": 115.2,
            },
            "destination": {
                "place_id": "real-destination-place-id",
                "name": "Destination",
                "lat": -8.6,
                "lng": 115.3,
            },
        }
    }

    route_points = route_points_from_booking(booking)

    assert route_points[0]["place_id"] == "real-pickup-place-id"
    assert route_points[0]["lat"] == -8.7
    assert route_points[1]["place_id"] == "real-destination-place-id"
