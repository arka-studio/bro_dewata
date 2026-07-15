# Driver Itinerary API

This document defines the Driver App contract for tour/custom-package itinerary execution.

## Purpose

Use these endpoints when a driver is assigned to a booking that has an itinerary, for example:

- `tour_package`
- `custom_package`
- future multi-stop charter/rental jobs

The driver app must read itinerary data from the booking snapshot, not directly from the package master data.

## Source of Truth

Driver app source of truth:

```text
booking.itinerary_snapshot
```

If a booking does not yet have `itinerary_snapshot`, the backend will try to generate a safe snapshot from booking fields such as:

- `selected_destinations`
- `destinations`
- `pickup_location`
- `dropoff_location`
- `route.pickup`
- `route.destination`

The generated snapshot is saved back to the booking so item IDs remain stable.

## Authentication

All endpoints require driver JWT bearer auth:

```http
Authorization: Bearer <driver_access_token>
```

The booking must be assigned to the authenticated driver. Otherwise the API returns `404`.

---

## 1. Get Job Itinerary

```http
GET /api/driver/jobs/{booking_id}/itinerary
Authorization: Bearer <driver_access_token>
```

### Success Response

```json
{
  "ok": true,
  "data": {
    "booking_id": "68678f4b8b7a7f45d35c1199",
    "booking_code": "BD-PKG-20260715-0001",
    "service_type": "tour_package",
    "status": "accepted",
    "trip_status": "accepted",
    "itinerary_status": "not_started",
    "progress": {
      "total": 5,
      "completed": 0,
      "skipped": 0,
      "arrived": 0,
      "pending": 5,
      "done": 0,
      "is_completed": false,
      "current_item_id": "pickup_1"
    },
    "items": [
      {
        "id": "pickup_1",
        "day": 1,
        "sequence": 1,
        "type": "pickup",
        "title": "Hotel Pickup",
        "description": "Pickup customer before starting the itinerary.",
        "location": {
          "name": "Hotel Pickup",
          "address": "Ubud",
          "lat": -8.506,
          "lng": 115.262,
          "place_id": ""
        },
        "estimated_duration_minutes": 30,
        "status": "pending",
        "is_required": true
      }
    ]
  }
}
```

### Item Statuses

```text
pending
arrived
completed
skipped
```

`completed` and `skipped` count as done for itinerary progress.

---

## 2. Mark Item Arrived

```http
POST /api/driver/jobs/{booking_id}/itinerary/{item_id}/arrived
Authorization: Bearer <driver_access_token>
Content-Type: application/json
```

Request body is optional:

```json
{
  "lat": -8.575,
  "lng": 115.289,
  "note": "Arrived with customer"
}
```

The backend updates the item status to `arrived`, stores timestamp, optional note, optional driver location, and writes a log to `booking_itinerary_logs`.

---

## 3. Mark Item Complete

```http
POST /api/driver/jobs/{booking_id}/itinerary/{item_id}/complete
Authorization: Bearer <driver_access_token>
Content-Type: application/json
```

Request body is optional:

```json
{
  "lat": -8.575,
  "lng": 115.289,
  "note": "Customer finished this stop"
}
```

The backend updates the item status to `completed`.

---

## 4. Skip Item

```http
POST /api/driver/jobs/{booking_id}/itinerary/{item_id}/skip
Authorization: Bearer <driver_access_token>
Content-Type: application/json
```

Request body is required because skip must have a reason or note:

```json
{
  "reason": "Customer requested to skip",
  "note": "Customer wants to go directly to Tegalalang"
}
```

The backend updates the item status to `skipped` and stores `skip_reason`.

---

## Flutter Flow

Recommended app behavior:

1. Driver accepts the job.
2. Driver opens job detail.
3. App calls `GET /api/driver/jobs/{booking_id}/itinerary`.
4. If `items` is empty, hide itinerary UI and show normal transfer/dropoff UI.
5. For each item, show:
   - title
   - type
   - address
   - open maps button if lat/lng exists
   - current status
   - Arrived / Complete / Skip actions
6. Refresh itinerary after every action using the response payload.
7. When `progress.is_completed=true`, show itinerary completed state.

## Notes

This API does not replace the existing trip completion endpoint:

```http
POST /api/driver/jobs/{job_id}/complete
```

For now, itinerary completion and trip completion are separate. A tour can have all itinerary items completed while the booking still needs the normal trip completion action, depending on product flow.
