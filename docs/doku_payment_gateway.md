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

## Sandbox configuration

Copy the DOKU variables from `.env.example` into the deployment environment. Required values:

```env
DOKU_IS_PRODUCTION=false
DOKU_CHECKOUT_CLIENT_ID=
DOKU_CHECKOUT_SECRET_KEY=
DOKU_CHECKOUT_BASE_URL=https://api-sandbox.doku.com

DOKU_SNAP_CLIENT_ID=
DOKU_SNAP_CLIENT_SECRET=
DOKU_SNAP_PRIVATE_KEY_PATH=credentials/doku/merchant_private_key.pem
DOKU_SNAP_BASE_URL=https://api-sandbox.doku.com
DOKU_SNAP_MERCHANT_ID=
DOKU_SNAP_NOTIFICATION_PARTNER_ID=

DOKU_QRIS_TERMINAL_ID=A01
DOKU_QRIS_POSTAL_CODE=80361
DOKU_QRIS_FEE_TYPE=1
DOKU_PAYMENT_EXPIRY_MINUTES=30
DOKU_TIMEOUT_SECONDS=30
```

The private key must be provisioned outside Git. The repository already ignores the entire `credentials/` directory.

## Notification URL

Register this public HTTPS endpoint in DOKU sandbox and production:

```text
https://<deployment-domain>/api/payments/doku/webhook
```

The endpoint verifies either:

- DOKU Checkout Non-SNAP headers: `Client-Id`, `Request-Id`, `Request-Timestamp`, `Signature`.
- DOKU SNAP headers: `X-PARTNER-ID`, `X-EXTERNAL-ID`, `X-TIMESTAMP`, `X-SIGNATURE`, `Authorization`.

Set `DOKU_SNAP_NOTIFICATION_PARTNER_ID` to the inbound DOKU partner ID supplied during onboarding. When it is blank, the endpoint still requires a non-empty partner ID and validates the HMAC signature.

## Virtual Account onboarding values

Each VA payment method requires values supplied by DOKU:

- Partner Service ID.
- DGPC `customerNo` prefix / Prefix Sub BIN Merchant.

Configure them in **Admin → Payment Settings** for BCA, BNI, BRI, and Mandiri. Do not invent these values. The payment page displays `virtualAccountData.virtualAccountNo` returned by DOKU.

## Cutover

1. Configure sandbox credentials and the private key.
2. Configure QRIS Merchant ID.
3. Configure Partner Service ID and DGPC prefix for every VA method.
4. Register the notification URL.
5. Test card, QRIS, and each VA end-to-end.
6. In **Admin → Payment Settings**, click **Route All to DOKU**.
7. Keep Midtrans and Xendit credentials available until DOKU settlement has been reconciled.

Existing payment method documents are not force-routed during application startup. The explicit admin cutover prevents an incomplete DOKU configuration from breaking live payments.

## Required sandbox matrix

- Card success, pending, closed checkout, and failed retry.
- QRIS success and expiry.
- BCA, BNI, BRI, and Mandiri VA success and expiry.
- Invalid webhook signature.
- Duplicate webhook delivery.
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
