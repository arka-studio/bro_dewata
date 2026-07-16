# Driver Onboarding API

Driver registration now follows a verification pipeline similar to marketplace driver apps.

## Driver Types

```text
with_unit   = driver brings their own vehicle
_driver_only = not used; use driver_only
driver_only = driver without vehicle, for future unit pairing/manual operations
```

Auto-dispatch currently only selects `with_unit` drivers or legacy drivers that already have vehicle services.

---

## 1. Register

```http
POST /api/driver/auth/register
```

```json
{
  "first_name": "Alam",
  "last_name": "Studio",
  "phone": "081319935137",
  "email": "alam@example.com",
  "password": "secret123",
  "city": "Denpasar",
  "area": "Bali",
  "terms_accepted": true
}
```

Response returns driver tokens so the app can continue onboarding:

```json
{
  "ok": true,
  "message": "Driver registration started.",
  "data": {
    "_id": "...",
    "status": "pending",
    "verification_status": "pending",
    "onboarding_status": "in_progress",
    "is_active": false,
    "is_online": false
  },
  "access_token": "...",
  "refresh_token": "..."
}
```

Pending drivers can login/upload documents, but cannot go online.

---

## 2. Set Driver Type

```http
PATCH /api/driver/onboarding/driver-type
Authorization: Bearer <token>
```

```json
{"driver_type": "with_unit"}
```

Allowed values:

```text
with_unit
driver_only
```

---

## 3. Set Services

```http
PATCH /api/driver/onboarding/services
```

```json
{
  "service_types": ["airport_transfer", "private_drop_off", "tour_package"]
}
```

---

## 4. Emergency Contact

```http
PATCH /api/driver/onboarding/emergency-contact
```

```json
{
  "name": "Nur",
  "relationship": "spouse",
  "phone": "08123456789",
  "address": "Denpasar"
}
```

---

## 5. Accessibility

```http
PATCH /api/driver/onboarding/accessibility
```

```json
{
  "has_disability": false,
  "disability_type": null,
  "note": ""
}
```

---

## 6. Vehicle Info, only for `with_unit`

```http
PATCH /api/driver/onboarding/vehicle
```

```json
{
  "type": "MPV",
  "brand": "Toyota",
  "model": "Avanza",
  "color": "Hitam",
  "year": 2022,
  "plate_number": "DK 1234 EWE",
  "tier_id": "standart",
  "max_pax": 4,
  "max_luggage": 2,
  "services": {
    "airport_transfer": true,
    "private_drop_off": true,
    "tour_package": true
  }
}
```

---

## 7. Upload Document/Image

```http
POST /api/driver/onboarding/documents
Content-Type: multipart/form-data
```

Fields:

```text
document_type = vehicle_registration
file = image
expires_at = 2027-07-15 optional
```

Document types:

```text
profile_photo
selfie_with_id_card
id_card_photo
driver_license
skck
vehicle_registration   # STNK
vehicle_front_photo
vehicle_back_photo
vehicle_interior_photo
```

`vehicle_registration` means STNK.

---

## 8. Requirements

```http
GET /api/driver/onboarding/requirements
```

The app must use this endpoint instead of hardcoding SKCK/STNK rules.

Requirement values:

```text
mandatory
optional
disabled
```

---

## 9. Submit Onboarding

```http
POST /api/driver/onboarding/submit
```

Backend checks mandatory steps and documents based on admin configuration.

---

## 10. Admin Requirement Config

```http
GET   /api/admin/driver-verification-requirements
POST  /api/admin/driver-verification-requirements
PATCH /api/admin/driver-verification-requirements/{requirement_id}
```

Example: set SKCK mandatory.

```json
{
  "requirement": "mandatory"
}
```

---

## 11. Admin Review

```http
GET  /api/admin/drivers/{driver_id}/documents
POST /api/admin/driver-documents/{document_id}/approve
POST /api/admin/driver-documents/{document_id}/reject
POST /api/admin/drivers/{driver_id}/approve
POST /api/admin/drivers/{driver_id}/reject
```

Driver approval sets:

```json
{
  "status": "approved",
  "verification_status": "approved",
  "onboarding_status": "approved",
  "is_active": true
}
```

---

## Online Status Guard

```http
PATCH /api/driver/me/online-status
```

Pending/rejected/submitted drivers cannot go online.

Approved driver can go online.

`driver_only` can be approved and online later, but is not selected by auto-dispatch until unit pairing is implemented.
