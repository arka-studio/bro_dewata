from __future__ import annotations

import logging
import time
from typing import Any
import httpx

logger = logging.getLogger(__name__)

# Country ISO2 -> Currency Code mapping
COUNTRY_TO_CURRENCY: dict[str, str] = {
    "ID": "IDR",
    "AU": "AUD",
    "US": "USD",
    "SG": "SGD",
    "GB": "GBP",
    "JP": "JPY",
    "MY": "MYR",
    "DE": "EUR",
    "FR": "EUR",
    "IT": "EUR",
    "ES": "EUR",
    "NL": "EUR",
    "BE": "EUR",
    "AT": "EUR",
    "FI": "EUR",
    "IE": "EUR",
    "PT": "EUR",
    "GR": "EUR",
}

# Supported currencies list
SUPPORTED_CURRENCIES = [
    {"code": "IDR", "symbol": "Rp", "label": "IDR - Rupiah", "flag": "🇮🇩"},
    {"code": "USD", "symbol": "$", "label": "USD - US Dollar", "flag": "🇺🇸"},
    {"code": "AUD", "symbol": "A$", "label": "AUD - Australian Dollar", "flag": "🇦🇺"},
    {"code": "SGD", "symbol": "S$", "label": "SGD - Singapore Dollar", "flag": "🇸🇬"},
    {"code": "EUR", "symbol": "€", "label": "EUR - Euro", "flag": "🇪🇺"},
    {"code": "GBP", "symbol": "£", "label": "GBP - British Pound", "flag": "🇬🇧"},
    {"code": "JPY", "symbol": "¥", "label": "JPY - Japanese Yen", "flag": "🇯🇵"},
    {"code": "MYR", "symbol": "RM", "label": "MYR - Malaysian Ringgit", "flag": "🇲🇾"},
]

# Fallback conversion rates: 1 Target Currency = X IDR
DEFAULT_RATES_FROM_IDR: dict[str, float] = {
    "IDR": 1.0,
    "USD": 16200.0,
    "AUD": 10600.0,
    "SGD": 12100.0,
    "EUR": 17500.0,
    "GBP": 20500.0,
    "JPY": 105.0,
    "MYR": 3600.0,
}

_cached_rates: dict[str, float] = dict(DEFAULT_RATES_FROM_IDR)
_last_fetch_time: float = 0.0
_CACHE_TTL_SECONDS: float = 43200.0  # 12 hours


from datetime import datetime, timezone
from app.core.database import get_collection


async def get_exchange_rates() -> dict[str, float]:
    global _cached_rates, _last_fetch_time
    now = time.time()
    if _cached_rates and _cached_rates != DEFAULT_RATES_FROM_IDR and (now - _last_fetch_time < _CACHE_TTL_SECONDS):
        return _cached_rates

    # 1. Check MongoDB currency_rates collection first
    try:
        col = get_collection("currency_rates")
        doc = await col.find_one({"_id": "latest_rates"})
        if doc and doc.get("rates_from_idr"):
            db_rates = doc["rates_from_idr"]
            last_ts = float(doc.get("last_fetch_timestamp") or 0.0)
            _cached_rates = {k: float(v) for k, v in db_rates.items()}
            _last_fetch_time = last_ts
            if now - last_ts < _CACHE_TTL_SECONDS:
                return _cached_rates
    except Exception as db_exc:
        logger.warning("[GeoCurrencyService] Could not read currency_rates from DB: %s", db_exc)

    # 2. Fetch fresh rates from external API
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get("https://open.er-api.com/v6/latest/IDR")
            if resp.status_code == 200:
                data = resp.json()
                rates = data.get("rates") or {}
                new_rates = {"IDR": 1.0}
                for item in SUPPORTED_CURRENCIES:
                    code = item["code"]
                    if code == "IDR":
                        continue
                    if code in rates and rates[code] > 0:
                        new_rates[code] = round(1.0 / float(rates[code]), 2)
                    else:
                        new_rates[code] = DEFAULT_RATES_FROM_IDR.get(code, 1.0)
                _cached_rates = new_rates
                _last_fetch_time = now

                # 3. Overwrite / Upsert document into MongoDB collection 'currency_rates'
                try:
                    col = get_collection("currency_rates")
                    await col.update_one(
                        {"_id": "latest_rates"},
                        {
                            "$set": {
                                "base_currency": "IDR",
                                "rates_from_idr": new_rates,
                                "updated_at": datetime.now(timezone.utc).isoformat(),
                                "last_fetch_timestamp": now,
                            }
                        },
                        upsert=True,
                    )
                    logger.info("[GeoCurrencyService] Saved & overwrote latest exchange rates in MongoDB 'currency_rates'")
                except Exception as save_exc:
                    logger.warning("[GeoCurrencyService] Failed to save rates to MongoDB: %s", save_exc)
    except Exception as exc:
        logger.warning("[GeoCurrencyService] Failed to fetch live exchange rates: %s", exc)

    return _cached_rates


def country_to_currency(country_code: str | None) -> str:
    if not country_code:
        return "IDR"
    code = str(country_code).strip().upper()
    if code in ("ID", "INDONESIA"):
        return "IDR"
    return COUNTRY_TO_CURRENCY.get(code, "USD")


def convert_price(
    amount_idr: float | int | None,
    target_currency: str,
    markup_multiplier: float = 1.0,
) -> float:
    if amount_idr is None:
        return 0.0
    try:
        amt = float(amount_idr)
    except (ValueError, TypeError):
        return 0.0

    target = str(target_currency or "IDR").strip().upper()
    if target == "IDR":
        return amt

    rate_in_idr = _cached_rates.get(target) or DEFAULT_RATES_FROM_IDR.get(target, 16200.0)
    if rate_in_idr <= 0:
        return amt

    multiplier = float(markup_multiplier or 1.0)
    if multiplier <= 0:
        multiplier = 1.0

    converted = (amt * multiplier) / rate_in_idr
    if target == "JPY":
        return float(round(converted))
    return float(round(converted, 2))


def format_converted_price(
    amount_idr: float | int | None,
    target_currency: str = "IDR",
    markup_multiplier: float = 1.0,
) -> str:
    if amount_idr is None or amount_idr == "":
        return "-"

    target = str(target_currency or "IDR").strip().upper()
    if target == "IDR":
        try:
            val = float(amount_idr)
            formatted = f"{val:,.0f}".replace(",", ".")
            return f"Rp {formatted}"
        except (ValueError, TypeError):
            return str(amount_idr)

    converted = convert_price(amount_idr, target, markup_multiplier=markup_multiplier)
    symbols = {
        "USD": "$",
        "AUD": "A$",
        "SGD": "S$",
        "EUR": "€",
        "GBP": "£",
        "JPY": "¥",
        "MYR": "RM ",
    }
    symbol = symbols.get(target, f"{target} ")
    if target == "JPY":
        return f"{symbol}{converted:,.0f}"
    return f"{symbol}{converted:,.2f}"
