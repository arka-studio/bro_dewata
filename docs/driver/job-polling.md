# Driver Job Polling API

Use this endpoint as the driver's polling fallback for new job offers.

## Driver Jobs Screen

Use this endpoint to load the Driver Jobs screen after a driver accepts a job.

```http
GET /api/driver/jobs?date=today
Authorization: Bearer <driver_access_token>
```

`date` defaults to `today`. Later, the app can send a `YYYY-MM-DD` value.

Success response:

```json
{
  "success": true,
  "date": "2026-07-03",
  "display_date": "Friday, Jul 3",
  "total_assignments": 2,
  "driver": {
    "id": "driver_123",
    "name": "Wayan Driver",
    "avatar_url": "https://cdn.brodewata.com/drivers/wayan.webp",
    "status": "online"
  },
  "jobs": [
    {
      "id": "job_001",
      "booking_id": "job_001",
      "status": "confirmed",
      "status_label": "Confirmed",
      "scheduled_time": "2026-07-03T09:30:00+08:00",
      "display_time": "09:30 AM",
      "starts_in_minutes": 45,
      "starts_in_label": "Starts in 45m",
      "passenger": {
        "name": "Sarah Connor",
        "phone": "+628123456789",
        "passenger_count": 2
      },
      "vehicle_type": "Standard SUV",
      "pickup": {
        "label": "Ngurah Rai International Airport (DPS)",
        "address": "Arrival Terminal, Gate 3",
        "lat": -8.7467,
        "lng": 115.1671
      },
      "dropoff": {
        "label": "Grand Hyatt Bali",
        "address": "Nusa Dua, ITDC Complex",
        "lat": -8.8011,
        "lng": 115.231
      },
      "route_summary": "Ngurah Rai International Airport (DPS) to Grand Hyatt Bali",
      "can_start": true,
      "can_complete": false
    }
  ]
}
```

Status labels are always English:

- `confirmed`: `Confirmed`
- `on_trip`: `On Trip`
- `completed`: `Completed`
- `cancelled`: `Cancelled`

Do not show `Jalan`; use `On Trip`.

## Complete Job

Mark an `on_trip` job as completed.

```http
POST /api/driver/jobs/{job_id}/complete
Authorization: Bearer <driver_access_token>
Content-Type: application/json

{
  "lat": -8.8011,
  "lng": 115.231,
  "note": "Passenger dropped off"
}
```

Success response:

```json
{
  "success": true,
  "job": {
    "id": "job_001",
    "status": "completed",
    "status_label": "Completed",
    "completed_at": "2026-07-03T10:25:00+08:00"
  }
}
```

Rules:

- The job must belong to the authenticated driver.
- The job status must be `on_trip`.
- Existing legacy `trip_started` jobs are accepted as `on_trip` for compatibility.
- The API stores `completed_at`, `complete_location`, `complete_note`, and `updated_at`.

## Ride OTP Note

Ride OTP is generated in the payment/booking flow after payment is paid.

Use this endpoint when the driver taps Start Trip and enters the passenger Ride OTP:

```http
POST /api/driver/jobs/{job_id}/ride-otp/verify
Authorization: Bearer <driver_access_token>
Content-Type: application/json

{
  "otp": "123456",
  "lat": -8.7467,
  "lng": 115.1671
}
```

Success response:

```json
{
  "success": true,
  "job": {
    "id": "job_001",
    "status": "on_trip",
    "status_label": "On Trip",
    "started_at": "2026-07-03T09:35:00+08:00"
  }
}
```

Rules:

- The job must belong to the authenticated driver.
- The Ride OTP must be active and match the booking's generated OTP.
- On success, booking status becomes `on_trip`.
- The response never exposes `ride_otp` or OTP hash/code.

## Endpoint

```http
GET /api/driver/jobs/poll
Authorization: Bearer <driver_access_token>
```

The driver should be online before polling:

```http
PATCH /api/driver/me/online-status
Authorization: Bearer <driver_access_token>
Content-Type: application/json

{
  "is_online": true
}
```

## No Active Job

```json
{
  "ok": true,
  "data": {
    "has_job": false,
    "reason": "no_active_offer",
    "poll_interval_seconds": 5,
    "server_time": "2026-07-03T06:30:00.000000+00:00",
    "job": null
  }
}
```

Common `reason` values:

- `no_active_offer`: no job offer is waiting for this driver.
- `driver_not_online_or_not_approved`: driver is offline, inactive, or not approved.
- `invalid_driver_id`: token contains an invalid driver id.
- `booking_not_found`: offer exists, but the booking cannot be loaded.

## Active Job Offer

```json
{
  "ok": true,
  "data": {
    "has_job": true,
    "reason": "active_offer",
    "poll_interval_seconds": 5,
    "seconds_remaining": 94,
    "server_time": "2026-07-03T06:30:26.000000+00:00",
    "job": {
      "offer_id": "68678f4b8b7a7f45d35c1201",
      "booking_id": "68678f4b8b7a7f45d35c1199",
      "booking_code": "BD-AT-20260703-0001",
      "service_type": "airport_transfer",
      "status": "offered",
      "offered_at": "2026-07-03T06:30:00.000000+00:00",
      "expires_at": "2026-07-03T06:32:00.000000+00:00",
      "preview": {
        "booking_id": "68678f4b8b7a7f45d35c1199",
        "booking_code": "BD-AT-20260703-0001",
        "service_type": "airport_transfer",
        "status": "assigned",
        "route": {
          "pickup_name": "I Gusti Ngurah Rai International Airport",
          "pickup_address": "Denpasar",
          "destination_name": "Ubud Monkey Forest",
          "destination_address": "Jl. Monkey Forest, Ubud",
          "distance_text": "36.4 km",
          "duration_text": "75 min"
        },
        "schedule": {
          "date": "2026-07-03",
          "time": "14:30",
          "transfer_type": "pickup"
        },
        "passengers": {
          "adults": 2,
          "children": 0,
          "luggage": 2
        },
        "vehicle": {
          "label": "Toyota Avanza",
          "tier_id": "standard"
        },
        "pricing": {
          "currency": "IDR",
          "estimated_total": 350000
        }
      },
      "actions": {
        "accept_url": "/api/driver/jobs/68678f4b8b7a7f45d35c1199/accept",
        "reject_url": "/api/driver/jobs/68678f4b8b7a7f45d35c1199/status",
        "detail_url": "/api/driver/jobs/68678f4b8b7a7f45d35c1199"
      }
    }
  }
}
```

## Accept Job

```http
POST /api/driver/jobs/{booking_id}/accept
Authorization: Bearer <driver_access_token>
```

## Reject Job

```http
POST /api/driver/jobs/{booking_id}/status
Authorization: Bearer <driver_access_token>
Content-Type: application/json

{
  "status": "rejected",
  "note": "Too far from pickup point"
}
```

## Flutter Polling Notes

Recommended behavior:

1. Start polling after driver is online.
2. Use `poll_interval_seconds` from the response.
3. Show the offer screen when `has_job` is `true`.
4. Stop polling while the accept/reject request is in progress.
5. If `seconds_remaining` reaches `0`, close the offer screen and poll again.
6. Stop polling when driver goes offline or logs out.

## Assignment Timeout Behavior

- Every job offer expires after 120 seconds.
- If the driver accepts within 120 seconds, the booking status becomes `accepted`.
- If the driver rejects, the backend immediately offers the job to the next eligible driver.
- If the driver does not accept or reject within 120 seconds, the backend marks that offer as `timeout` and offers the job to the next eligible driver.
- A driver who rejects or ignores until timeout is stored in `assignment.excluded_driver_ids` and will not receive the same order again.
- If no eligible driver remains, the booking is marked:

```json
{
  "status": "no_driver_available",
  "assignment": {
    "status": "no_driver_available",
    "reason": "no_eligible_driver",
    "excluded_driver_ids": ["68678f4b8b7a7f45d35c2201"],
    "search_stopped": true
  }
}
```

When `assignment.search_stopped` is `true`, the backend will not auto-search drivers for that order again.
