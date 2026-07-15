# Bro Dewata Driver App API Documentation

## Base URL

All paths are relative to the active backend domain.

```text
https://brodewata.com
```

Local development:

```text
http://127.0.0.1:8000
```

## Authentication

Driver APIs use JWT Bearer auth. Every driver endpoint except login requires:

```http
Authorization: Bearer <driver_access_token>
```

Admin APIs use the existing admin web cookie session.

---

# 1. Driver Mobile APIs

## 1.1 Login

```http
POST /api/driver/auth/login
Content-Type: application/json
```

Request:

```json
{
  "email_or_phone": "made@example.com",
  "password": "password123"
}
```

Success response:

```json
{
  "access_token": "eyJhbGci...",
  "refresh_token": "eyJhbGci..."
}
```

## 1.2 Refresh Token

```http
POST /api/driver/auth/refresh
Content-Type: application/json
```

Request:

```json
{
  "refresh_token": "eyJhbGci..."
}
```

Success response:

```json
{
  "access_token": "eyJhbGci...",
  "refresh_token": "eyJhbGci..."
}
```

## 1.3 Get Driver Profile

```http
GET /api/driver/me
Authorization: Bearer <driver_access_token>
```

Success response:

```json
{
  "ok": true,
  "data": {
    "_id": "60d5ec...",
    "name": "Made",
    "phone": "628123456789",
    "is_online": true,
    "rating": 5.0
  }
}
```

## 1.4 Update Online Status

```http
PATCH /api/driver/me/online-status
Authorization: Bearer <driver_access_token>
Content-Type: application/json
```

Request:

```json
{
  "is_online": true
}
```

When `is_online=true`, backend retries paid transport bookings waiting for an online driver.

## 1.5 Register FCM Token

```http
POST /api/driver/me/fcm-token
Authorization: Bearer <driver_access_token>
Content-Type: application/json
```

Request:

```json
{
  "token": "fcm_token_from_driver_device",
  "platform": "android",
  "device_id": "optional-device-id"
}
```

Success response:

```json
{
  "ok": true,
  "data": {
    "driver_id": "60d5ec...",
    "fcm_token_registered": true
  }
}
```

## 1.6 Upload Avatar

```http
POST /api/driver/me/avatar
Authorization: Bearer <driver_access_token>
Content-Type: multipart/form-data
```

Field:

```text
file=<image>
```

Success response:

```json
{
  "ok": true,
  "avatar_url": "https://..."
}
```

---

# 2. Dashboard and Jobs

## 2.1 Dashboard

```http
GET /api/driver/dashboard?date=2026-07-15
Authorization: Bearer <driver_access_token>
```

`date` is optional and defaults to today's Bali date.

## 2.2 List Jobs

```http
GET /api/driver/jobs?status=active&date=2026-07-15
Authorization: Bearer <driver_access_token>
```

Supported `status` values:

```text
new
active
completed
cancelled
all
```

## 2.3 Poll Current Job Offer

```http
GET /api/driver/jobs/poll
Authorization: Bearer <driver_access_token>
```

No active offer:

```json
{
  "ok": true,
  "data": {
    "has_job": false,
    "reason": "no_active_offer",
    "poll_interval_seconds": 5,
    "server_time": "2026-07-15T06:30:00+00:00",
    "job": null
  }
}
```

Active offer:

```json
{
  "ok": true,
  "data": {
    "has_job": true,
    "reason": "active_offer",
    "poll_interval_seconds": 5,
    "seconds_remaining": 94,
    "job": {
      "offer_id": "68678f...",
      "booking_id": "68678f...",
      "booking_code": "BD-AT-20260715-0001",
      "service_type": "airport_transfer",
      "status": "offered",
      "preview": {},
      "actions": {
        "accept_url": "/api/driver/jobs/{booking_id}/accept",
        "reject_url": "/api/driver/jobs/{booking_id}/status",
        "detail_url": "/api/driver/jobs/{booking_id}"
      }
    }
  }
}
```

Offer TTL is currently 120 seconds. If the driver rejects or times out, backend releases the booking and offers it to another eligible driver. Current implementation uses temporary skip rounds, not a permanent per-booking blacklist.

## 2.4 Get Job Detail

```http
GET /api/driver/jobs/{booking_id}
Authorization: Bearer <driver_access_token>
```

The booking must belong to the authenticated driver.

## 2.5 Accept Job

```http
POST /api/driver/jobs/{booking_id}/accept
Authorization: Bearer <driver_access_token>
```

Success response:

```json
{
  "ok": true,
  "data": {
    "status": "accepted"
  }
}
```

## 2.6 Reject Job

```http
POST /api/driver/jobs/{booking_id}/status
Authorization: Bearer <driver_access_token>
Content-Type: application/json
```

Request:

```json
{
  "status": "rejected",
  "note": "Too far from pickup point"
}
```

## 2.7 Update Job Status

```http
POST /api/driver/jobs/{booking_id}/status
Authorization: Bearer <driver_access_token>
Content-Type: application/json
```

Allowed normal transition:

```text
accepted -> on_the_way -> arrived -> trip_started -> completed
```

Request:

```json
{
  "status": "on_the_way",
  "note": "Leaving base camp"
}
```

## 2.8 Verify Ride OTP / Start Trip

```http
POST /api/driver/jobs/{job_id}/ride-otp/verify
Authorization: Bearer <driver_access_token>
Content-Type: application/json
```

Request:

```json
{
  "otp": "123456",
  "lat": -8.7467,
  "lng": 115.1671
}
```

On success, booking status becomes `on_trip`.

## 2.9 Complete Job

```http
POST /api/driver/jobs/{job_id}/complete
Authorization: Bearer <driver_access_token>
Content-Type: application/json
```

Request:

```json
{
  "lat": -8.8011,
  "lng": 115.231,
  "note": "Passenger dropped off"
}
```

The job must belong to the authenticated driver and must be `on_trip` or legacy `trip_started`.

## 2.10 Completed Job Summary

```http
GET /api/driver/jobs/{booking_id}/summary
Authorization: Bearer <driver_access_token>
```

---

# 3. Driver Location

```http
POST /api/driver/location
Authorization: Bearer <driver_access_token>
Content-Type: application/json
```

Request:

```json
{
  "lat": -8.7481,
  "lng": 115.1672,
  "booking_id": "optional_booking_id",
  "heading": 120.5,
  "speed": 45.0
}
```

Success response:

```json
{
  "ok": true,
  "data": {
    "ok": true
  }
}
```

---

# 4. Driver Itinerary APIs

Use these endpoints for tour/custom-package jobs with multi-stop itinerary execution.

Driver app must use booking itinerary snapshot:

```text
booking.itinerary_snapshot
```

If a booking has no snapshot, backend attempts to generate one from booking fields such as `selected_destinations`, `destinations`, pickup, and dropoff data, then saves it to the booking.

## 4.1 Get Job Itinerary

```http
GET /api/driver/jobs/{booking_id}/itinerary
Authorization: Bearer <driver_access_token>
```

Success response:

```json
{
  "ok": true,
  "data": {
    "booking_id": "68678f...",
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

## 4.2 Mark Stop Arrived

```http
POST /api/driver/jobs/{booking_id}/itinerary/{item_id}/arrived
Authorization: Bearer <driver_access_token>
Content-Type: application/json
```

Optional body:

```json
{
  "lat": -8.575,
  "lng": 115.289,
  "note": "Arrived with customer"
}
```

## 4.3 Mark Stop Complete

```http
POST /api/driver/jobs/{booking_id}/itinerary/{item_id}/complete
Authorization: Bearer <driver_access_token>
Content-Type: application/json
```

Optional body:

```json
{
  "lat": -8.575,
  "lng": 115.289,
  "note": "Customer finished this stop"
}
```

## 4.4 Skip Stop

```http
POST /api/driver/jobs/{booking_id}/itinerary/{item_id}/skip
Authorization: Bearer <driver_access_token>
Content-Type: application/json
```

Body is required:

```json
{
  "reason": "Customer requested to skip",
  "note": "Customer wants to go directly to Tegalalang"
}
```

Item statuses:

```text
pending
arrived
completed
skipped
```

The backend writes itinerary activity logs to `booking_itinerary_logs`.

---

# 5. Admin APIs

Admin endpoints require logged-in admin cookie session.

## 5.1 List Drivers

```http
GET /api/admin/drivers
```

## 5.2 Create Driver

```http
POST /api/admin/drivers
Content-Type: application/json
```

Request:

```json
{
  "name": "Bli Made",
  "email": "made@brodewata.com",
  "phone": "628123456789",
  "password": "securepassword",
  "vehicle": {
    "type": "MPV",
    "brand": "Toyota",
    "model": "Innova Reborn",
    "plate_number": "DK 8888 BD",
    "color": "Black",
    "max_pax": 6,
    "max_luggage": 4
  }
}
```

## 5.3 Update Driver

```http
PATCH /api/admin/drivers/{driver_id}
Content-Type: application/json
```

Request:

```json
{
  "is_active": true
}
```

Approving a driver requires an uploaded driver photo/avatar.

## 5.4 Manual Assign Driver

```http
POST /api/admin/bookings/{booking_id}/assign-driver
Content-Type: application/json
```

Request:

```json
{
  "driver_id": "60d5ec..."
}
```

---

# 6. Flutter MVP Sequence

Recommended driver app flow:

```text
login
-> store access_token + refresh_token
-> get profile
-> register FCM token
-> upload avatar if needed
-> go online
-> poll /api/driver/jobs/poll
-> show incoming offer
-> accept or reject
-> load job detail
-> if itinerary exists, load itinerary
-> verify Ride OTP to start trip
-> update itinerary stops if tour/custom package
-> complete job
-> go offline
```

For incoming jobs, use both FCM and polling. FCM is fast path; polling is fallback.
