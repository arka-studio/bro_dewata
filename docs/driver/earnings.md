# Driver Earnings API

Endpoint ini mengambil jumlah pendapatan driver untuk hari ini dan minggu berjalan. Semua batas tanggal dihitung menggunakan waktu Bali (`Asia/Makassar`, UTC+8).

## Endpoint

```http
GET /api/driver/earnings
Authorization: Bearer <driver_access_token>
```

Endpoint tidak menerima query parameter. Driver ditentukan dari access token, sehingga driver tidak dapat mengambil pendapatan driver lain.

## Aturan perhitungan

- Hanya booking dengan `status: completed` yang dihitung.
- Booking harus mempunyai `driver_id` yang sama dengan driver pada access token.
- Tanggal pendapatan ditentukan dari `completed_at`, bukan tanggal pickup atau `updated_at`.
- Pendapatan harian dihitung mulai pukul 00:00 sampai sebelum 00:00 hari berikutnya.
- Pendapatan mingguan dihitung dari Senin 00:00 sampai sebelum Senin berikutnya.
- Nilai booking diambil dari total harga final/estimasi yang tersedia pada data pricing.

## Contoh request

```bash
curl "https://example.com/api/driver/earnings" \
  -H "Authorization: Bearer eyJ..."
```

## Contoh respons berhasil

```json
{
  "ok": true,
  "data": {
    "timezone": "Asia/Makassar",
    "currency": "IDR",
    "daily": {
      "date": "2026-07-31",
      "completed_jobs": 2,
      "amount": 650000
    },
    "weekly": {
      "start_date": "2026-07-27",
      "end_date": "2026-08-02",
      "completed_jobs": 8,
      "amount": 2750000
    }
  }
}
```

`daily.amount` dan `weekly.amount` berupa angka, bukan teks berformat mata uang. Gunakan nilai `currency` untuk menampilkannya di aplikasi.

## Respons error

Token tidak ada, tidak valid, atau kedaluwarsa:

```json
{"detail": "Could not validate credentials"}
```

Driver pada token tidak ditemukan:

```json
{"detail": "Driver not found"}
```

Status HTTP yang mungkin dikembalikan:

- `200 OK`: data berhasil diambil.
- `401 Unauthorized`: access token tidak valid.
- `404 Not Found`: akun driver tidak ditemukan.
