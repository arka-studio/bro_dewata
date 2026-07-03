# Driver Online and Offline Status API

This document describes how the driver app sets driver availability to online or offline.

## Base URL

Use the active Bro Dewata backend base URL.

Example:

```text
https://brodewata.com
```

Local development example:

```text
http://127.0.0.1:8000
```

All endpoints below are relative to that base URL.

## Authentication

This endpoint requires the driver JWT returned by `POST /api/driver/auth/login`.

Send the token in the `Authorization` header:

```http
Authorization: Bearer <driver_access_token>
```

## Update Online Status

Set the driver as online or offline.

```http
PATCH /api/driver/me/online-status
Authorization: Bearer <driver_access_token>
Content-Type: application/json
```

## Set Driver Online

Use this when the driver is ready to receive job offers.

### Request Body

```json
{
  "is_online": true
}
```

### Success Response

```http
200 OK
Content-Type: application/json
```

```json
{
  "ok": true,
  "data": {
    "_id": "60d5ec49f1a2c30012345678",
    "name": "Made",
    "email": "made@example.com",
    "phone": "628123456789",
    "photo_url": "",
    "is_active": true,
    "is_online": true,
    "role": "driver",
    "vehicle": {
      "type": "MPV",
      "brand": "Toyota",
      "model": "Avanza",
      "plate_number": "DK 1234 ABC",
      "color": "Black",
      "max_pax": 4,
      "max_luggage": 2,
      "services": {
        "airport_transfer": true,
        "private_drop_off": true
      }
    },
    "rating": 5.0,
    "updated_at": "2026-07-03T07:30:00.000000+00:00"
  }
}
```

When `is_online` is set to `true`, backend will also try to dispatch any paid transport bookings that are waiting for an online driver.

## Set Driver Offline

Use this when the driver is not available to receive new job offers.

### Request Body

```json
{
  "is_online": false
}
```

### Success Response

```http
200 OK
Content-Type: application/json
```

```json
{
  "ok": true,
  "data": {
    "_id": "60d5ec49f1a2c30012345678",
    "name": "Made",
    "email": "made@example.com",
    "phone": "628123456789",
    "photo_url": "",
    "is_active": true,
    "is_online": false,
    "role": "driver",
    "vehicle": {
      "type": "MPV",
      "brand": "Toyota",
      "model": "Avanza",
      "plate_number": "DK 1234 ABC",
      "color": "Black",
      "max_pax": 4,
      "max_luggage": 2,
      "services": {
        "airport_transfer": true,
        "private_drop_off": true
      }
    },
    "rating": 5.0,
    "updated_at": "2026-07-03T07:35:00.000000+00:00"
  }
}
```

When `is_online` is set to `false`, the driver will not be selected for new automatic job offers.

## Error Responses

Missing or invalid bearer token:

```http
401 Unauthorized
Content-Type: application/json
```

```json
{
  "detail": "Could not validate credentials"
}
```

Authenticated user is not a driver:

```http
403 Forbidden
Content-Type: application/json
```

```json
{
  "detail": "Not enough permissions. Must be a driver."
}
```

Invalid payload, for example missing `is_online`:

```http
422 Unprocessable Entity
Content-Type: application/json
```

```json
{
  "detail": [
    {
      "type": "missing",
      "loc": ["body", "is_online"],
      "msg": "Field required"
    }
  ]
}
```

Driver not found:

```http
404 Not Found
Content-Type: application/json
```

```json
{
  "detail": "Driver not found"
}
```

## Flutter Implementation Notes

Recommended app behavior:

1. Driver logs in and stores `access_token`.
2. Driver registers FCM token using `POST /api/driver/me/fcm-token`.
3. When driver taps "Go Online", call `PATCH /api/driver/me/online-status` with `{"is_online": true}`.
4. Start polling `GET /api/driver/job-offers/current` while online.
5. When driver taps "Go Offline", call `PATCH /api/driver/me/online-status` with `{"is_online": false}`.
6. Stop polling for job offers while offline.

Example online request using curl:

```bash
curl -X PATCH "https://brodewata.com/api/driver/me/online-status" \
  -H "Authorization: Bearer eyJhbGci..." \
  -H "Content-Type: application/json" \
  -d "{\"is_online\":true}"
```

Example offline request using curl:

```bash
curl -X PATCH "https://brodewata.com/api/driver/me/online-status" \
  -H "Authorization: Bearer eyJhbGci..." \
  -H "Content-Type: application/json" \
  -d "{\"is_online\":false}"
```

## Backend Behavior

Backend stores the current status in the authenticated driver's `driver_users` document:

- `is_online: true` means the driver can receive automatic job offers.
- `is_online: false` means the driver is excluded from new automatic job offers.
- `updated_at` is refreshed every time the status changes.

Automatic assignment only considers drivers that are active, approved, service-compatible, and online.
