"""
Application configuration.
All values are read from environment variables / .env file.
"""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # ── MongoDB Atlas ────────────────────────────────────────────────────────
    MONGO_URI: str = "mongodb://localhost:27017"
    MONGO_DB_NAME: str = "bro_dewata"

    # ── Application ──────────────────────────────────────────────────────────
    APP_ENV: str = "development"
    BASE_URL: str = "http://127.0.0.1:8000"
    SECRET_KEY: str = "change-me-in-production"
    DEBUG: bool = True
    CORS_ALLOW_ORIGINS: str = "*"

    # ── Business Contact ─────────────────────────────────────────────────────
    BRO_DEWATA_WHATSAPP_NUMBER: str = "628123456789"

    # ── Image Engine ─────────────────────────────────────────────────────────
    UPLOAD_DIR: str = "static/uploads"
    WEBP_QUALITY: int = 80
    MAX_IMAGE_DIMENSION: int = 1920  # px – longest edge

    # ── On-demand responsive image variants ──────────────────────────────────
    # Disabled by default. Enable only after the separate worker process is
    # running. An optional comma-separated allowlist supports safe canary rollout.
    IMAGE_VARIANT_ON_DEMAND_ENABLED: bool = False
    IMAGE_VARIANT_ALLOWED_SLUGS: str = ""
    IMAGE_VARIANT_VERSION: int = 1
    IMAGE_VARIANT_WEBP_QUALITY: int = 80
    IMAGE_VARIANT_MAX_IMAGES_PER_DESTINATION: int = 10
    IMAGE_VARIANT_MAX_SOURCE_BYTES: int = 15 * 1024 * 1024
    IMAGE_VARIANT_MAX_PIXELS: int = 20_000_000
    IMAGE_VARIANT_MIN_WIDTH: int = 320
    IMAGE_VARIANT_MIN_HEIGHT: int = 240
    IMAGE_VARIANT_MIN_ASPECT_RATIO: float = 0.4
    IMAGE_VARIANT_MAX_ASPECT_RATIO: float = 2.8
    IMAGE_VARIANT_STALE_JOB_MINUTES: int = 15
    IMAGE_VARIANT_WORKER_POLL_SECONDS: float = 2.0

    # ── Cloudflare R2 Storage ────────────────────────────────────────────────
    R2_ACCOUNT_ID: str = ""
    R2_ACCESS_KEY_ID: str = ""
    R2_SECRET_ACCESS_KEY: str = ""
    R2_BUCKET: str = ""
    R2_PUBLIC_BASE_URL: str = ""
    R2_PATH_PREFIX: str = "properties"
    R2_RENTAL_UNIT_PATH_PREFIX: str = "units/rental"

    # ── Brevo (Email) ────────────────────────────────────────────────────────
    BREVO_API_KEY: str = ""
    EMAIL_SENDER_NAME: str = "Bro Dewata"
    EMAIL_SENDER_ADDRESS: str = "noreply@brodewata.com"

    # ── Aviationstack (Flight Tracking) ──────────────────────────────────────
    AVIATIONSTACK_API_KEY: str = ""

    # ── Payment Gateway: Midtrans ────────────────────────────────────────────
    MIDTRANS_SERVER_KEY: str = ""
    MIDTRANS_CLIENT_KEY: str = ""
    MIDTRANS_IS_PRODUCTION: bool = False
    MIDTRANS_SNAP_BASE_URL: str = ""
    MIDTRANS_API_BASE_URL: str = ""

    # ── Payment Gateway: Xendit ──────────────────────────────────────────────
    XENDIT_SECRET_KEY: str = ""
    XENDIT_WEBHOOK_TOKEN: str = ""
    XENDIT_IS_PRODUCTION: bool = False
    XENDIT_API_BASE_URL: str = "https://api.xendit.co"
    XENDIT_PAYMENT_REQUESTS_PATH: str = "/v3/payment_requests"
    XENDIT_API_VERSION: str = "2024-11-11"
    XENDIT_COUNTRY: str = "ID"
    XENDIT_CURRENCY: str = "IDR"
    XENDIT_TIMEOUT_SECONDS: float = 30.0

    # ── Payment Gateway: DOKU ────────────────────────────────────────────────
    DOKU_IS_PRODUCTION: bool = False
    DOKU_CHECKOUT_CLIENT_ID: str = ""
    DOKU_CHECKOUT_SECRET_KEY: str = ""
    DOKU_CHECKOUT_BASE_URL: str = "https://api-sandbox.doku.com"
    DOKU_SNAP_CLIENT_ID: str = ""
    DOKU_SNAP_CLIENT_SECRET: str = ""
    DOKU_SNAP_PRIVATE_KEY: str = ""
    DOKU_SNAP_PRIVATE_KEY_PATH: str = "credentials/doku/merchant_private_key.pem"
    DOKU_SNAP_DOKU_PUBLIC_KEY: str = ""
    DOKU_SNAP_DOKU_PUBLIC_KEY_PATH: str = "credentials/doku/doku_public_key.pem"
    DOKU_SNAP_BASE_URL: str = "https://api-sandbox.doku.com"
    DOKU_SNAP_MERCHANT_ID: str = ""
    DOKU_SNAP_NOTIFICATION_PARTNER_ID: str = ""
    DOKU_SNAP_TOKEN_PATH: str = "/api/payments/doku/snap/access-token/b2b"
    DOKU_SNAP_TOKEN_TTL_SECONDS: int = 900
    DOKU_QRIS_TERMINAL_ID: str = "A01"
    DOKU_QRIS_POSTAL_CODE: str = "80361"
    DOKU_QRIS_FEE_TYPE: str = "1"
    DOKU_PAYMENT_EXPIRY_MINUTES: int = 30
    DOKU_TIMEOUT_SECONDS: float = 30.0
    DOKU_NOTIFICATION_PATH: str = "/api/payments/doku/webhook"

    # ── External APIs ────────────────────────────────────────────────────────
    MAPBOX_API: str = ""
    MAPBOX_ACCESS_TOKEN: str = ""
    GEMINI_API_KEY: str = ""
    GENAI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-2.5-flash"
    GOOGLE_MAPS_API_KEY: str = ""

    # ── Firebase Auth: public/customer users only ────────────────────────────
    FIREBASE_PROJECT_ID: str = ""
    FIREBASE_WEB_API_KEY: str = ""
    FIREBASE_AUTH_DOMAIN: str = ""
    FIREBASE_APP_ID: str = ""
    FIREBASE_MESSAGING_SENDER_ID: str = ""
    FIREBASE_CLIENT_EMAIL: str = ""
    FIREBASE_PRIVATE_KEY: str = ""
    FIREBASE_PRIVATE_KEY_ID: str = ""
    FIREBASE_CLIENT_ID: str = ""
    FIREBASE_CLIENT_CERT_URL: str = ""
    FIREBASE_ADMIN_CREDENTIALS_PATH: str = "credentials/bro-dewata-firebase-adminsdk-fbsvc-c2cf84bb72.json"

    # ── Google Identity / FedCM: public/customer Google login only ───────────
    GOOGLE_OAUTH_CLIENT_ID: str = ""
    GOOGLE_FEDCM_CONFIG_URL: str = "https://accounts.google.com/gsi/fedcm.json"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )


settings = Settings()
