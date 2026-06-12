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
    "ok": true,
    "data": {
      "access_token": "eyJhbGci...",
      "token_type": "bearer",
      "driver": {
        "_id": "60d5ec...",
        "name": "Made",
        "email": "made@example.com",
        "phone": "628123456789",
        "vehicle": {
            "type": "MPV",
            "brand": "Toyota",
            "model": "Avanza",
            "plate_number": "DK 1234 ABC"
        }
      }
    }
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

### 1.4 Get Driver Dashboard
**`GET /api/driver/dashboard`**
Get daily summary and the next active job.
- **Headers:** `Authorization: Bearer <token>`
- **Response (200 OK):**
  ```json
  {
    "ok": true,
    "data": {
      "driver": { ... },
      "summary": {
        "today_jobs": 3,
        "completed": 1,
        "active_jobs": 1,
        "estimated_earnings": 350000
      },
      "next_job": { ... } // Detailed booking object or null
    }
  }
  ```

### 1.5 List Jobs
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

### 1.6 Get Job Details
**`GET /api/driver/jobs/{booking_id}`**
Retrieve full details of a specific job.
- **Headers:** `Authorization: Bearer <token>`
- **Response (200 OK):** Full booking object.

### 1.7 Accept Job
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

### 1.8 Update Job Status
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

### 1.9 Get Job Summary (Completed)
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

### 1.10 Update Location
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
