# Driver Job Polling API

Use this endpoint as the driver's polling fallback for new job offers.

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
