# DOKU Payment Gateway Runbook

## Implemented routing

| Bro Dewata method | Gateway mode | DOKU channel |
|---|---|---|
| Credit/debit card | DOKU Checkout hosted redirect | `CREDIT_CARD` |
| QRIS | SNAP Direct QRIS | `QRIS` |
| GoPay label | SNAP Direct QRIS | `QRIS` |
| OVO label | SNAP Direct QRIS | `QRIS` |
| DANA label | SNAP Direct QRIS | `QRIS` |
| ShopeePay label | SNAP Direct QRIS | `QRIS` |
| BCA VA | SNAP Direct VA | `VIRTUAL_ACCOUNT_BCA` |
| BNI VA | SNAP Direct VA | `VIRTUAL_ACCOUNT_BNI` |
| BRI VA | SNAP Direct VA | `VIRTUAL_ACCOUNT_BRI` |
| Mandiri VA | SNAP Direct VA | `VIRTUAL_ACCOUNT_BANK_MANDIRI` |

The e-wallet-labelled methods above are QRIS payments, not native wallet integrations.

## DOKU Back Office field mapping

| Back Office field | Bro Dewata configuration |
|---|---|
| Client ID | `DOKU_CHECKOUT_CLIENT_ID` and `DOKU_SNAP_CLIENT_ID` |
| Active Secret Key / Secret Key | `DOKU_CHECKOUT_SECRET_KEY` and `DOKU_SNAP_CLIENT_SECRET` |
| API Key | Not used by this Checkout/SNAP integration |
| DOKU Public Key | Save as `credentials/doku/doku_public_key.pem` |
| Merchant Public Key | Upload `credentials/doku/merchant_public_key.pem` |
| SNAP Token URL | `https://<domain>/api/payments/doku/snap/access-token/b2b` |

The Active Secret Key is used for both Non-SNAP Checkout HMAC and SNAP symmetric HMAC. The DOKU Public Key verifies token requests sent by DOKU. The Merchant Private Key signs Bro Dewata token requests to DOKU and must never be uploaded or committed.

## Sandbox configuration

```env
DOKU_IS_PRODUCTION=false

DOKU_CHECKOUT_CLIENT_ID=<CLIENT_ID_FROM_DOKU>
DOKU_SNAP_CLIENT_ID=<SAME_CLIENT_ID>
DOKU_CHECKOUT_SECRET_KEY=<ACTIVE_SECRET_KEY_FROM_DOKU>
DOKU_SNAP_CLIENT_SECRET=<SAME_ACTIVE_SECRET_KEY>

DOKU_CHECKOUT_BASE_URL=https://api-sandbox.doku.com
DOKU_SNAP_BASE_URL=https://api-sandbox.doku.com

DOKU_SNAP_PRIVATE_KEY_PATH=credentials/doku/merchant_private_key.pem
DOKU_SNAP_DOKU_PUBLIC_KEY_PATH=credentials/doku/doku_public_key.pem
DOKU_SNAP_MERCHANT_ID=
DOKU_SNAP_NOTIFICATION_PARTNER_ID=
DOKU_SNAP_TOKEN_PATH=/api/payments/doku/snap/access-token/b2b
DOKU_SNAP_TOKEN_TTL_SECONDS=900

DOKU_QRIS_TERMINAL_ID=A01
DOKU_QRIS_POSTAL_CODE=80361
DOKU_QRIS_FEE_TYPE=1
DOKU_PAYMENT_EXPIRY_MINUTES=30
DOKU_TIMEOUT_SECONDS=30
```

## Generate Merchant RSA keys

Run these commands on the deployment server or another secure machine:

```bash
mkdir -p credentials/doku
openssl genrsa -out credentials/doku/merchant_private_key.pem 2048
openssl rsa \
  -in credentials/doku/merchant_private_key.pem \
  -pubout \
  -out credentials/doku/merchant_public_key.pem
chmod 600 credentials/doku/merchant_private_key.pem
```

Upload the contents of `merchant_public_key.pem` through **Edit Merchant Public Key**. Copy the Back Office **DOKU Public Key** into `credentials/doku/doku_public_key.pem`. The repository ignores the entire `credentials/` directory.

## SNAP Token URL

Configure this under **Settings → API Keys → Pengaturan SNAP → Token URL**:

```text
https://<deployment-domain>/api/payments/doku/snap/access-token/b2b
```

DOKU calls this endpoint to obtain an access token before sending SNAP payment notifications. Bro Dewata verifies DOKU's RSA signature using the DOKU Public Key, issues a 15-minute opaque token, stores only its SHA-256 hash, and validates that token on subsequent notifications.

## Notification URL

Register this public HTTPS endpoint for every enabled SNAP VA/QRIS channel and for card notifications:

```text
https://<deployment-domain>/api/payments/doku/webhook
```

The URL must be publicly reachable over HTTPS. The webhook verifies the access token, timestamp, partner identity, signature, amount, and duplicate-delivery fingerprint.

## Checkout Expired Notification

Bro Dewata treats an expired DOKU Checkout order as final. Customers do not recover or reopen an expired checkout; they must create a new booking and receive a new payment/order.

Configure the DOKU Checkout **Expired URL** under **Settings → Checkout Appearance → Expired Settings**:

```text
https://<deployment-domain>/api/payments/doku/expired
```

The endpoint uses the existing DOKU Checkout (Non-SNAP) signature verification and the existing payment status service. DOKU Checkout `order.status=ORDER_EXPIRED` is mapped to the internal `expired` status even when `transaction.status` is still `PENDING`.

The existing payment update flow then handles the booking update and releases booking locks for the final `expired` state. Duplicate/resend notifications are protected by the same DOKU notification fingerprint mechanism used by the existing webhook flow.

**Recover Abandoned Cart must remain disabled for Bro Dewata.** `ORDER_RECOVERED` is intentionally not implemented because an expired booking must be booked again.

## Virtual Account onboarding values

Each VA payment method requires values supplied by DOKU:

- Partner Service ID.
- DGPC `customerNo` prefix / Prefix Sub BIN Merchant.

Configure them in **Admin → Payment Settings** for BCA, BNI, BRI, and Mandiri. Do not invent these values. The payment page displays `virtualAccountData.virtualAccountNo` returned by DOKU.

## Cutover

1. Configure sandbox credentials.
2. Generate the Merchant key pair and upload the Merchant Public Key.
3. Store the DOKU Public Key on the server.
4. Configure the SNAP Token URL.
5. Configure QRIS Merchant ID.
6. Configure Partner Service ID and DGPC prefix for every VA method.
7. Register notification URLs, including the Checkout Expired URL.
8. Test card, QRIS, and each VA end-to-end.
9. In **Admin → Payment Settings**, click **Route All to DOKU**.
10. Keep Midtrans and Xendit credentials available until DOKU settlement has been reconciled.

Existing payment method documents are not force-routed during application startup. The explicit admin cutover prevents incomplete DOKU configuration from breaking live payments.

## Required sandbox matrix

- Inbound SNAP token success, invalid signature, and expired token.
- Card success, pending, closed checkout, and failed retry.
- QRIS success and expiry.
- BCA, BNI, BRI, and Mandiri VA success and expiry.
- Checkout `ORDER_EXPIRED` notification while transaction status is `PENDING`.
- Invalid expired-notification signature.
- Duplicate/resend expired notification.
- Amount mismatch.
- Unknown transaction notification.
- Status recovery after a missed notification.
- Existing valid pending payment reuse.

## Status and idempotency

- Webhook payloads are deduplicated using a SHA-256 fingerprint.
- Unmatched notifications are stored in `doku_webhook_inbox`.
- The amount is validated before a booking is marked paid.
- A paid transaction cannot regress to pending or failed; only refund may move it from paid.
- Provider status polling is throttled to once per 60 seconds and does not run during the first 60 seconds after payment creation.

## Rollback

Open **Admin → Payment Settings** and route affected methods back to `midtrans` or `xendit`. The legacy provider configuration is retained in each payment method document for rollback.
