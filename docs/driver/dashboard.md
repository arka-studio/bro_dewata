# Driver Dashboard API

This endpoint returns the driver profile, daily summary, and next job in one request.

## Endpoint

```http
GET /api/driver/dashboard
Authorization: Bearer <driver_access_token>
```

Optional query:

- `date`: `YYYY-MM-DD`. Defaults to today's Bali date.

Example:

```http
GET /api/driver/dashboard?date=2026-07-03
Authorization: Bearer <driver_access_token>
```

## Success Response

```json
{
  "ok": true,
  "data": {
    "driver": {
      "id": "driver_123",
      "name": "Wayan Driver",
      "avatar_url": "https://cdn.brodewata.com/drivers/wayan.webp",
      "status": "online",
      "rating": 4.9
    },
    "summary": {
      "date": "2026-07-03",
      "jobs_done": 12,
      "earnings": 1450000,
      "currency": "IDR"
    },
    "next_job": {
      "id": "job_789",
      "booking_id": "job_789",
      "booking_code": "BD-AT-20260703-0001",
      "type": "pickup",
      "pickup_time": "2026-07-03T14:30:00+08:00",
      "pickup_label": "Ubud Monkey Forest",
      "pickup_address": "Jl. Monkey Forest, Ubud",
      "pickup_lat": -8.519268,
      "pickup_lng": 115.260327,
      "dropoff_label": "Hotel / Next itinerary location",
      "distance_km": 3.2,
      "customer": {
        "name": "Alex Johnson",
        "rating": 4.9
      },
      "map_preview_url": "https://www.google.com/maps/dir/?api=1&origin=-8.519268%2C115.260327&destination=-8.506854%2C115.262477&travelmode=driving"
    }
  }
}
```

`next_job` is `null` when the driver has no remaining assigned or active job for the requested date.

## Summary Rules

- `summary.date`: requested date, or today's Bali date when omitted.
- `summary.jobs_done`: completed jobs for that date.
- `summary.earnings`: sum of completed job totals for that date.
- `summary.currency`: first available booking currency, defaulting to `IDR`.

## Next Job Rules

The backend picks the earliest non-completed and non-cancelled job for the requested date.

The dashboard supports both current transport booking fields (`request_details`, `route`, `pricing`) and older booking fields (`schedule`, `pickup`, `destination`, `price`).
