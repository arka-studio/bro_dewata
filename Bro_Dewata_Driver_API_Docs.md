# Bro Dewata Driver App API Documentation

## Base URL
All API paths listed below are relative to your base domain, e.g., `http://127.0.0.1:8000`.

## Authentication
- **Admin APIs**: Requires existing cookie session (`brod_access_token`).
- **Driver APIs**: Requires Bearer Token. Include it in the header for every request except `/api/driver/auth/login`.
  ```http
  Authorization: Bearer <your_access_token>
  ```

---

## 1. Driver Mobile APIs

### 1.1 Login
**`POST /api/driver/auth/login`**
Authenticate a driver using email/phone and password.
- **Request Body (JSON):**
  ```json
  {
    "email_or_phone": "made@example.com",
    "password": "password123"
  }
  ```
- **Response (200 OK):**
  ```json
  {
    "access_token": "eyJhbGci..."
  }
  ```

### 1.2 Get Driver Profile
**`GET /api/driver/me`**
Retrieve the current logged-in driver's profile.
- **Headers:** `Authorization: Bearer <token>`
- **Response (200 OK):**
  ```json
  {
    "ok": true,
    "data": {
      "_id": "...",
      "name": "Made",
      "is_online": true,
      "rating": 5.0,
      ...
    }
  }
  ```

### 1.3 Update Online Status
**`PATCH /api/driver/me/online-status`**
Toggle the driver's online/offline availability.
- **Headers:** `Authorization: Bearer <token>`
- **Request Body (JSON):**
  ```json
  {
    "is_online": true
  }
  ```
- **Response:** Updated driver profile.

### 1.4 Register FCM Token
**`POST /api/driver/me/fcm-token`**
Register the current device's Firebase Cloud Messaging token after driver login.
- **Headers:** `Authorization: Bearer <token>`
- **Request Body (JSON):**
  ```json
  {
    "token": "fcm_token_from_driver_device",
    "platform": "android",
    "device_id": "optional-device-id"
  }
  ```
- **Response (200 OK):**
  ```json
  {
    "ok": true,
    "data": {
      "driver_id": "60d5ec...",
      "fcm_token_registered": true
    }
  }
  ```

### 1.5 Get Driver Dashboard
**`GET /api/driver/dashboard`**
Get the driver's daily summary and next job in one request.
- **Headers:** `Authorization: Bearer <token>`
- **Query Parameters (Optional):**
  - `date`: Format `YYYY-MM-DD`. Defaults to today's Bali date.
- **Response (200 OK):**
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

### 1.6 List Jobs
**`GET /api/driver/jobs`**
Retrieve jobs assigned to the driver.
- **Headers:** `Authorization: Bearer <token>`
- **Query Parameters (Optional):**
  - `status`: `new` (assigned), `active` (accepted/on_the_way/arrived/trip_started), `completed`, `cancelled`, `all`
  - `date`: Format `YYYY-MM-DD`
- **Example:** `GET /api/driver/jobs?status=active&date=2026-06-12`
- **Response (200 OK):**
  ```json
  {
    "ok": true,
    "items": [ { ... } ],
    "total": 1
  }
  ```

### 1.7 Poll Current Job Offer
**`GET /api/driver/jobs/poll`**
Poll the driver's current job offer. Use this after the driver goes online.
- **Headers:** `Authorization: Bearer <token>`
- **Response with no active offer (200 OK):**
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
- **Response with active offer (200 OK):**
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
        "preview": { "...": "safe job preview" },
        "actions": {
          "accept_url": "/api/driver/jobs/68678f4b8b7a7f45d35c1199/accept",
          "reject_url": "/api/driver/jobs/68678f4b8b7a7f45d35c1199/status",
          "detail_url": "/api/driver/jobs/68678f4b8b7a7f45d35c1199"
        }
      }
    }
  }
  ```

### 1.8 Get Job Details
**`GET /api/driver/jobs/{booking_id}`**
Retrieve full details of a specific job.
- **Headers:** `Authorization: Bearer <token>`
- **Response (200 OK):** Full booking object.

### 1.9 Accept Job
**`POST /api/driver/jobs/{booking_id}/accept`**
Accept a newly assigned job.
- **Headers:** `Authorization: Bearer <token>`
- **Response (200 OK):**
  ```json
  {
    "ok": true,
    "data": { "status": "accepted", ... }
  }
  ```

### 1.10 Update Job Status
**`POST /api/driver/jobs/{booking_id}/status`**
Progress the job through its lifecycle.
- **Headers:** `Authorization: Bearer <token>`
- **Allowed Transitions:** 
  `accepted` -> `on_the_way` -> `arrived` -> `trip_started` -> `completed`
- **Request Body (JSON):**
  ```json
  {
    "status": "on_the_way",
    "note": "Leaving base camp"
  }
  ```
- **Response (200 OK):** Updated booking object.

### 1.11 Get Job Summary (Completed)
**`GET /api/driver/jobs/{booking_id}/summary`**
Get simplified summary for a completed trip.
- **Headers:** `Authorization: Bearer <token>`
- **Response (200 OK):**
  ```json
  {
    "ok": true,
    "data": {
      "booking_code": "BD-2026-0001",
      "status": "completed",
      "price": { "estimated_total": 350000, "final_total": null },
      ...
    }
  }
  ```

### 1.12 Update Location
**`POST /api/driver/location`**
Ping driver's GPS location.
- **Headers:** `Authorization: Bearer <token>`
- **Request Body (JSON):**
  ```json
  {
    "lat": -8.7481,
    "lng": 115.1672,
    "booking_id": "optional_booking_id",
    "heading": 120.5,
    "speed": 45.0
  }
  ```
- **Response (200 OK):** `{ "ok": true }`

---

## 2. Admin APIs
*Note: These endpoints require you to be logged in as an Admin via the web portal (Cookie auth).*

### 2.1 List Drivers
**`GET /api/admin/drivers`**
Retrieve all drivers in the system.

### 2.2 Create Driver
**`POST /api/admin/drivers`**
Register a new driver account.
- **Request Body (JSON):**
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

### 2.3 Update Driver
**`PATCH /api/admin/drivers/{driver_id}`**
Update driver status or profile.
- **Request Body (JSON):**
  ```json
  {
    "is_active": false
  }
  ```

### 2.4 Assign Booking to Driver
**`POST /api/admin/bookings/{booking_id}/assign-driver`**
Assign a pending booking to a specific driver.
- **Request Body (JSON):**
  ```json
  {
    "driver_id": "60d5ec..."
  }
  ```
- **Response:** The booking status will change to `assigned` and a snapshot of the driver's info will be attached.
